"""Small GEDCOM editor for MacFamilyTree exports (UTF-8, notes as NOTE records; reads any line ending, writes CR).

Meant for applying a batch of structured operations to a copy of an export, so the result can be
imported into a NEW MacFamilyTree tree. Every operation checks its precondition and
raises Problem when the tree does not look as the item expects; the caller records it and goes on.
"""
import random
import re


class Problem(Exception):
    pass


class Done(Exception):
    """The change is already in the tree."""


class Node:
    __slots__ = ("level", "xref", "tag", "value", "children")

    def __init__(self, level, tag, value="", xref=None, children=None):
        self.level, self.tag, self.value, self.xref = level, tag, value, xref
        self.children = children or []

    def sub(self, tag):
        return [c for c in self.children if c.tag == tag]

    def first(self, tag):
        for c in self.children:
            if c.tag == tag:
                return c
        return None

    def val(self, tag, default=""):
        c = self.first(tag)
        return c.value if c else default

    def add(self, tag, value="", index=None):
        n = Node(self.level + 1, tag, value)
        if index is None:
            self.children.append(n)
        else:
            self.children.insert(index, n)
        return n

    def relevel(self, level):
        self.level = level
        for c in self.children:
            c.relevel(level + 1)

    def lines(self):
        head = f"{self.level} " + (f"{self.xref} " if self.xref else "") + self.tag
        out = [head + (f" {self.value}" if self.value != "" else "")]
        for c in self.children:
            out.extend(c.lines())
        return out


LINE = re.compile(r"^(\d+) (?:(@[^@]+@) )?(\S+)(?: (.*))?$")


def parse(path):
    text = open(path, "rb").read().decode("utf-8")
    raw = text.replace("\r\n", "\r").replace("\n", "\r").split("\r")  # MFT writes CR; accept LF too
    roots, stack = [], []
    for line in raw:
        if not line:
            continue
        m = LINE.match(line)
        if not m:
            raise ValueError("bad line: " + line[:80])
        lvl = int(m.group(1))
        n = Node(lvl, m.group(3), m.group(4) if m.group(4) is not None else "", m.group(2))
        while stack and stack[-1].level >= lvl:
            stack.pop()
        if stack:
            stack[-1].children.append(n)
        else:
            roots.append(n)
        stack.append(n)
    return roots


def write(roots, path):
    out = []
    for r in roots:
        out.extend(r.lines())
    open(path, "wb").write(("\r".join(out) + "\r").encode("utf-8"))


MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def norm_date(d):
    """'28/07/1735' and '28 Jul 1735' both become '28 JUL 1735'; other text upper-cased and trimmed."""
    d = (d or "").strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{3,4})", d)
    if m:
        return f"{int(m.group(1))} {MONTHS[int(m.group(2)) - 1]} {int(m.group(3))}"
    d = re.sub(r"\s+", " ", d).upper()
    d = re.sub(r"^0(\d) ", r"\1 ", d)
    return d


class Tree:
    def __init__(self, path):
        self.roots = parse(path)
        self.by_xref = {r.xref: r for r in self.roots if r.xref}
        self.places = {r.value: r for r in self.roots if r.tag == "_PLAC"}
        self.used = set(self.by_xref)
        self.log = []

    def save(self, path):
        write(self.roots, path)

    # ---------- records ----------
    def new_xref(self):
        while True:
            x = f"@{random.randint(10000000, 99999999)}@"
            if x not in self.used:
                self.used.add(x)
                return x

    def _insert_record(self, rec, before_tag=None):
        # keep MFT's order: INDI, FAM, ... NOTE ... TRLR at the end; insert before the first record of a later kind
        order = {"INDI": 0, "FAM": 1, "NOTE": 2, "_PLAC": 3}
        k = order.get(rec.tag, 2)
        idx = len(self.roots) - 1  # before TRLR
        for i, r in enumerate(self.roots):
            if r.tag in order and order[r.tag] > k:
                idx = i
                break
        self.roots.insert(idx, rec)
        if rec.xref:
            self.by_xref[rec.xref] = rec

    def indi(self, xref, name=None):
        r = self.by_xref.get(xref)
        if r is None or r.tag != "INDI":
            raise Problem(f"{xref} not found")
        if name:
            full = " ".join(n.value.replace("/", " ") for n in r.sub("NAME"))
            for part in name.lower().split():
                if part not in full.lower():
                    raise Problem(f"{xref} is '{r.val('NAME')}', expected '{name}'")
        return r

    def fam(self, xref):
        r = self.by_xref.get(xref)
        if r is None or r.tag != "FAM":
            raise Problem(f"family {xref} not found")
        return r

    def name(self, rec):
        return rec.val("NAME").replace("/", "").strip()

    # ---------- notes ----------
    def note_text(self, node):
        out = []
        for n in node.sub("NOTE"):
            if n.value.startswith("@"):
                rec = self.by_xref.get(n.value)
                if rec:
                    out.append(" ".join(x for x in [rec.value] + [c.value for c in rec.children if c.tag in ("CONT", "CONC")] if x))
            else:
                out.append(n.value)
        return " ".join(out).strip()

    def add_note(self, node, text):
        """Note on a person, family or event node. If the node already has a note, the text becomes a new
        paragraph of that note (MFT shows one note per item); same text already there: Done."""
        text = text.strip()
        if text[:60] in self.note_text(node):
            raise Done("note already there")
        refs = [n for n in node.sub("NOTE") if n.value.startswith("@") and n.value in self.by_xref]
        if refs:
            self.by_xref[refs[0].value].children.insert(
                len([c for c in self.by_xref[refs[0].value].children if c.tag in ("CONT", "CONC")]),
                Node(1, "CONT", text))
            return
        x = self.new_xref()
        rec = Node(0, "NOTE", "", x, [Node(1, "CONT", text)])
        self._insert_record(rec)
        # MFT puts NOTE after the event's own data and before CHAN/_CRE
        idx = len(node.children)
        for i, c in enumerate(node.children):
            if c.tag in ("CHAN", "_CRE", "FAMS", "FAMC", "_FID", "HUSB", "WIFE", "CHIL", "_STF", "_STE", "_FAV", "_NKY"):
                idx = i
                break
        node.children.insert(idx, Node(node.level + 1, "NOTE", x))

    # ---------- places ----------
    def place_node(self, parent, text):
        if text not in self.places:
            raise Problem(f"place '{text}' does not exist")
        p = parent.add("PLAC", text)
        p.add("FORM", "City,County,State,Country")
        pr = self.places[text]
        for c in pr.children:
            if c.tag in ("MAP", "_COR"):
                if c.tag == "MAP":
                    m = p.add("MAP")
                    for g in c.children:
                        m.add(g.tag, g.value)
                else:
                    cor = parent.add("_COR")
                    for g in c.children:
                        cor.add(g.tag, g.value)
        return p

    # ---------- events ----------
    def events(self, rec, tag, date=None):
        evs = rec.sub(tag)
        if date is not None:
            nd = norm_date(date)
            evs = [e for e in evs if norm_date(e.val("DATE")) == nd]
        return evs

    def event(self, rec, tag, date=None, must=True):
        evs = self.events(rec, tag, date)
        if len(evs) == 1:
            return evs[0]
        if not evs:
            if must:
                have = ", ".join(f"{e.tag} {e.val('DATE')}" for e in rec.children if e.tag in ("BIRT", "CHR", "DEAT", "BURI", "MARR", "ENGA"))
                raise Problem(f"{self.name(rec) if rec.tag == 'INDI' else rec.xref}: no {tag} {date or ''} (has: {have})")
            return None
        if date is None:
            raise Problem(f"{rec.xref}: {len(evs)} {tag} events, which one?")
        return evs[0]

    def add_event(self, rec, tag, date=None, place=None, note=None, typ=None):
        if date is not None:
            for e in rec.sub(tag):
                if norm_date(e.val("DATE")) == norm_date(date) and (place is None or e.val("PLAC") == place):
                    if note:
                        try:
                            self.add_note(e, note)
                        except Done:
                            pass
                    raise Done(f"{tag} {date} already there")
        # insert after the last event or SEX/NAME, before NOTE/CHAN/FAMS
        idx = len(rec.children)
        for i, c in enumerate(rec.children):
            if c.tag in ("NOTE", "CHAN", "_CRE", "FAMS", "FAMC", "_FID", "HUSB", "WIFE", "CHIL", "_STF", "_STE", "_FAV", "_NKY", "OCCU"):
                idx = i
                break
        ev = Node(1, tag)
        rec.children.insert(idx, ev)
        ev.relevel(1)
        if typ:
            ev.add("TYPE", typ)
        if date:
            ev.add("DATE", date)
        if place:
            self.place_node(ev, place)
        if note:
            self.add_note(ev, note)
        return ev

    def delete_event(self, rec, tag, date=None, allow_notes=False):
        ev = self.event(rec, tag, date)
        if not allow_notes:
            txt = self.note_text(ev)
            if ev.first("SOUR") is not None or (txt and not txt.startswith("-IF")):
                raise Problem(f"{tag} {date} has a note or source: '{txt[:60]}'")
        rec.children.remove(ev)

    def set_date(self, rec, tag, old, new):
        evs = self.events(rec, tag, new)
        if evs and not self.events(rec, tag, old):
            raise Done(f"{tag} already {new}")
        ev = self.event(rec, tag, old)
        d = ev.first("DATE")
        if d is None:
            d = ev.add("DATE", new, index=0)
        d.value = new
        return ev

    def set_place(self, ev, place):
        old = ev.first("PLAC")
        idx = ev.children.index(old) if old else len(ev.children)
        for t in ("PLAC", "_COR"):
            for c in ev.sub(t):
                ev.children.remove(c)
        if place:
            tmp = Node(ev.level, ev.tag)
            self.place_node(tmp, place)
            for i, c in enumerate(tmp.children):
                ev.children.insert(min(idx + i, len(ev.children)), c)
                c.relevel(ev.level + 1)

    # ---------- names ----------
    def add_name_variation(self, rec, given, surname):
        for n in rec.sub("NAME"):
            g = n.val("GIVN") or n.value.split("/")[0].strip()
            s = n.val("SURN") or (n.value.split("/")[1].strip() if "/" in n.value else "")
            if g.strip().lower() == given.lower() and s.strip().lower() == surname.lower():
                raise Done(f"name {given} {surname} already there")
        last = max(i for i, c in enumerate(rec.children) if c.tag == "NAME")
        n = Node(1, "NAME", f"{given} /{surname}/")
        n.add("TYPE", "variation")
        if given:
            n.add("GIVN", given)
        if surname:
            n.add("SURN", surname)
        rec.children.insert(last + 1, n)
        return n

    def set_main_given(self, rec, given):
        n = rec.sub("NAME")[0]
        sur = n.val("SURN")
        n.value = f"{given} /{sur}/"
        g = n.first("GIVN")
        if g:
            g.value = given
        else:
            n.add("GIVN", given, 0)

    # ---------- people and families ----------
    def new_person(self, given, surname, sex):
        x = self.new_xref()
        rec = Node(0, "INDI", "", x)
        n = rec.add("NAME", f"{given} /{surname}/")
        if given:
            n.add("GIVN", given)
        if surname:
            n.add("SURN", surname)
        rec.add("SEX", sex)
        self._insert_record(rec)
        return rec

    def new_family(self, husb=None, wife=None):
        x = self.new_xref()
        f = Node(0, "FAM", "", x)
        self._insert_record(f)
        if husb is not None:
            self.link_spouse(f, husb, "HUSB")
        if wife is not None:
            self.link_spouse(f, wife, "WIFE")
        return f

    def _append_link(self, rec, tag, value):
        rec.children.append(Node(1, tag, value))

    def link_spouse(self, fam, person, role):
        if fam.first(role) is not None and fam.val(role) != person.xref:
            raise Problem(f"family {fam.xref} already has {role} {fam.val(role)}")
        if fam.val(role) == person.xref:
            raise Done("spouse already linked")
        idx = 0
        for i, c in enumerate(fam.children):
            if c.tag in ("HUSB",) and role == "WIFE":
                idx = i + 1
            elif c.tag in ("CHIL", "CHAN", "_CRE", "NOTE") and idx == 0:
                pass
        # MFT order: events, NOTE, CHAN, _CRE, HUSB, WIFE, CHIL
        pos = len(fam.children)
        for i, c in enumerate(fam.children):
            if c.tag == "CHIL" or (role == "HUSB" and c.tag == "WIFE"):
                pos = i
                break
        fam.children.insert(pos, Node(1, role, person.xref))
        if not any(c.tag == "FAMS" and c.value == fam.xref for c in person.children):
            self._append_link(person, "FAMS", fam.xref)

    def unlink_spouse(self, fam, person, role):
        if fam.val(role) != person.xref:
            raise Problem(f"{person.xref} is not {role} of {fam.xref}")
        fam.children = [c for c in fam.children if not (c.tag == role and c.value == person.xref)]
        person.children = [c for c in person.children if not (c.tag == "FAMS" and c.value == fam.xref)]

    def add_child(self, fam, child):
        if any(c.tag == "CHIL" and c.value == child.xref for c in fam.children):
            raise Done("child already linked")
        fam.children.append(Node(1, "CHIL", child.xref))
        if not any(c.tag == "FAMC" and c.value == fam.xref for c in child.children):
            self._append_link(child, "FAMC", fam.xref)

    def remove_child(self, fam, child):
        if not any(c.tag == "CHIL" and c.value == child.xref for c in fam.children):
            raise Problem(f"{child.xref} is not a child of {fam.xref}")
        fam.children = [c for c in fam.children if not (c.tag == "CHIL" and c.value == child.xref)]
        child.children = [c for c in child.children if not (c.tag == "FAMC" and c.value == fam.xref)]

    def parents_family(self, person):
        fx = [c.value for c in person.children if c.tag == "FAMC"]
        return [self.by_xref[x] for x in fx if x in self.by_xref]

    def spouse_families(self, person):
        fx = [c.value for c in person.children if c.tag == "FAMS"]
        return [self.by_xref[x] for x in fx if x in self.by_xref]

    def add_parents(self, child, father, mother, note=None):
        """New couple father x mother (each (given, surname)), child linked. Problem if the child has parents."""
        if self.parents_family(child):
            fams = self.parents_family(child)
            names = [self.name(self.by_xref[f.val('HUSB')]) if f.val('HUSB') in self.by_xref else '-' for f in fams]
            raise Problem(f"{self.name(child)} already has parents ({', '.join(names)})")
        h = self.new_person(father[0], father[1], "M") if father else None
        w = self.new_person(mother[0], mother[1], "F") if mother else None
        f = self.new_family(h, w)
        self.add_child(f, child)
        if note:
            self.add_note(f, note)
        return f, h, w

    def family_of(self, a, b):
        for f in self.spouse_families(a):
            if b.xref in (f.val("HUSB"), f.val("WIFE")):
                return f
        raise Problem(f"no family of {a.xref} and {b.xref}")

    def merge(self, keep, drop):
        """Move everything of drop onto keep (events, names, notes, links), then remove drop."""
        for c in list(drop.children):
            if c.tag in ("CHAN", "_CRE", "SEX"):
                continue
            if c.tag == "NAME":
                continue
            if c.tag in ("FAMS", "FAMC"):
                fam = self.by_xref.get(c.value)
                if fam is None:
                    continue
                for fc in fam.children:
                    if fc.value == drop.xref and fc.tag in ("HUSB", "WIFE", "CHIL"):
                        fc.value = keep.xref
                if not any(k.tag == c.tag and k.value == c.value for k in keep.children):
                    keep.children.append(Node(1, c.tag, c.value))
                # a family can now list keep twice as child
                seen, newc = set(), []
                for fc in fam.children:
                    key = (fc.tag, fc.value)
                    if fc.tag == "CHIL" and key in seen:
                        continue
                    seen.add(key)
                    newc.append(fc)
                fam.children = newc
                continue
            if c.tag == "_FID":
                if keep.first("_FID") is None:
                    keep.children.append(c)
                continue
            keep.children.append(c)
        self.roots.remove(drop)
        del self.by_xref[drop.xref]

    # ---------- place list ----------
    def rename_place(self, old, new):
        if old not in self.places:
            raise Problem(f"place '{old}' not found")
        if new in self.places:
            raise Problem(f"place '{new}' already exists, merge instead")
        rec = self.places.pop(old)
        rec.value = new
        self.places[new] = rec
        n = self._replace_place_refs(old, new, rec)
        return n

    def merge_place(self, drop, into):
        if drop not in self.places:
            raise Problem(f"place '{drop}' not found")
        if into not in self.places:
            raise Problem(f"place '{into}' not found")
        rec = self.places.pop(drop)
        self.roots.remove(rec)
        return self._replace_place_refs(drop, into, self.places[into])

    def set_coords(self, place, lat, lon):
        if place not in self.places:
            raise Problem(f"place '{place}' not found")
        rec = self.places[place]
        for t in ("MAP", "_COR"):
            for c in rec.sub(t):
                rec.children.remove(c)
        m = rec.add("MAP")
        m.add("LONG", ("E" if lon >= 0 else "W") + f"{abs(lon):.6f}")
        m.add("LATI", ("N" if lat >= 0 else "S") + f"{abs(lat):.6f}")
        cor = rec.add("_COR")
        for key, v in (("LA", abs(lat)), ("LO", abs(lon))):
            d = int(v)
            mm = int((v - d) * 60)
            s = int(round(((v - d) * 60 - mm) * 60))
            if s == 60:
                s, mm = 0, mm + 1
            cor.add(f"_{key}D", str(d))
            cor.add(f"_{key}M", str(mm))
            cor.add(f"_{key}S", str(s))
        # reorder to MFT's _LAD _LAM _LAS _LOD _LOM _LOS
        return self._replace_place_refs(place, place, rec)

    def _replace_place_refs(self, old, new, prec):
        count = 0

        def walk(node):
            nonlocal count
            for c in list(node.children):
                if c.tag == "PLAC" and c.value == old:
                    count += 1
                    parent = node
                    idx = parent.children.index(c)
                    for t in ("PLAC", "_COR"):
                        for x in parent.sub(t):
                            parent.children.remove(x)
                    tmp = Node(parent.level, parent.tag)
                    tmp.children = []
                    p = Node(parent.level + 1, "PLAC", new)
                    p.add("FORM", "City,County,State,Country")
                    for pc in prec.children:
                        if pc.tag == "MAP":
                            m = p.add("MAP")
                            for g in pc.children:
                                m.add(g.tag, g.value)
                    parent.children.insert(idx, p)
                    cors = [pc for pc in prec.children if pc.tag == "_COR"]
                    if cors:
                        cor = Node(parent.level + 1, "_COR")
                        for g in cors[0].children:
                            cor.add(g.tag, g.value)
                        parent.children.insert(idx + 1, cor)
                    for x in p.children:
                        x.relevel(p.level + 1)
                else:
                    walk(c)

        for r in self.roots:
            if r.tag in ("INDI", "FAM"):
                walk(r)
        return count

    def place_count(self, text):
        n = 0

        def walk(node):
            nonlocal n
            for c in node.children:
                if c.tag == "PLAC" and c.value == text:
                    n += 1
                walk(c)

        for r in self.roots:
            if r.tag in ("INDI", "FAM"):
                walk(r)
        return n
