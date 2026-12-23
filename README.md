# Arbasoen

[![License](https://img.shields.io/github/license/barrynauta/arbasoen)](LICENSE) ![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white) [![Release](https://img.shields.io/github/v/release/barrynauta/arbasoen)](https://github.com/barrynauta/arbasoen/releases)

<img src="media/arbasoen-logo.png" width="299" alt="Arbasoen, pedigree PDF generator: a family tree growing out of a page">


[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/barrynauta/arbasoen/blob/main/arbasoen.ipynb)


Generates a PDF (via LaTeX) pedigree file (ahnentafel) from GEDCOM files. This implies the result starts with one person and works its way 'up' → ancestors.
Uses colab (or probably any other python notebook). 
Free GPU runtime. Demos provided, no need to connect your gdrive, just click and watch the result.

Questions? Contact me at [barry@nauta.be](mailto:barry@nauta.be)

## Examples

The following [examples](/examples) are available (based on arbasoen v1.0.0):
- `kennedy_nl.pdf` - Kennedy family tree in Dutch.
- `kennedy_en.pdf` - Kennedy family tree in English.
- `royals92_en.pdf` - Royal 92 family tree in English.

These are generated from the default GEDCOM demo files. Real examples, three family history books (Dutch, CC BY 4.0) made with a customised version of arbasoen, are published on Zenodo:
- Stamboom Familie Nauta - de Jonge [![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.23142859-blue)](https://doi.org/10.5281/zenodo.23142859)
- Stamboom Familie Nauta - Kieft [![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24715118-blue)](https://doi.org/10.5281/zenodo.24715118)
- Stamboom Familie de Jonge - van de Stouwe [![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24715182-blue)](https://doi.org/10.5281/zenodo.24715182)

## User manual
Although the colab cells should provide all the information, there is a dedicated [user manual](user_manual.md) available as well.

### Short version

* Select one of the demo files and give it a try
* Upload your own gedcom file and watch the result (set the start_id first!)
* Use a python script located on your gdrive for parameter setting and additional execution. See [skeleton_helper.py](examples/skeleton_helper.py) as example
  
## Tools

Next to the notebook, [tools/](tools/) holds command-line helpers for local use: checking a tree against Dutch archive indexes on Open Archives, bringing index scans and transcripts into the book, a marriage audit, and maps per generation on historical base maps. The [validate/](validate/) folder has the data-quality checks.

## License
MIT License, see the [LICENSE](LICENSE) file
