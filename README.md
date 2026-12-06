<div align="center">

# NutriScanner

### KNOW WHAT YOU EAT. OWN WHAT YOU CHOOSE.

**AI-powered nutrition label scanning & intelligent grocery basket analysis.**

Turn complex food labels into understandable nutritional insights, discover packaged foods and make more informed everyday choices.

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-180A03?style=for-the-badge&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![OpenCV](https://img.shields.io/badge/OpenCV-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)](https://opencv.org/)
[![Groq](https://img.shields.io/badge/Groq-Vision_AI-F55036?style=for-the-badge)](https://groq.com/)

[![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=flat-square&logo=javascript&logoColor=black)](https://developer.mozilla.org/en-US/docs/Web/JavaScript)
[![HTML5](https://img.shields.io/badge/HTML5-E34F26?style=flat-square&logo=html5&logoColor=white)](https://developer.mozilla.org/en-US/docs/Web/HTML)
[![CSS3](https://img.shields.io/badge/CSS3-1572B6?style=flat-square&logo=css3&logoColor=white)](https://developer.mozilla.org/en-US/docs/Web/CSS)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Open Food Facts](https://img.shields.io/badge/Open_Food_Facts-Product_Data-FF9D00?style=flat-square)](https://world.openfoodfacts.org/)

[Overview](#overview) · [Features](#key-features) · [Architecture](#system-architecture) · [Tech Stack](#technology-stack) · [Setup](#getting-started) · [Team](#developers)

</div>

---

## Overview

Nutrition labels often contain dense tables, unfamiliar terms and quantities that are difficult to compare. NutriScanner is a web application designed to bridge that gap through computer vision, AI-assisted label extraction and transparent, rule-based nutrition analysis.

The project combines two complementary experiences:

| **Nutrition Scanner** | **Smart Basket** |
| :--- | :--- |
| Scan a physical food package using a live camera feed. | Discover packaged products through the Open Food Facts catalogue. |
| Automatically locate nutrition labels or manually crop a frame. | Search by name, brand or category and inspect available product photos. |
| Extract nutrient values and interpret the nutritional profile. | Analyse individual products or a complete basket, with healthier choice suggestions. |

The goal is not simply to digitise a label, but to help users understand what the information means before making a food choice.

## Key Features

| Feature | What it does |
| :--- | :--- |
| Live label detection | Uses browser camera capture, computer vision and OCR-assisted detection to locate nutrition labels. |
| Flexible scanning | Supports automatic scanning, detected-label capture, full-frame scanning and manual cropping. |
| AI-assisted extraction | Uses Groq vision inference to read nutrient rows, serving information and available product details. |
| OCR fallback | Uses Tesseract to extract readable nutrition text when AI extraction is unavailable or unsuccessful. |
| Nutrition insights | Displays extracted nutrients, nutrition scores and food classifications based on available label data. |
| Smart Basket | Browse products, inspect nutrition and packaging information, add items and adjust quantities. |
| Intelligent search | Provides local and cached type-ahead suggestions, category filters and paginated search. |
| Regional catalogue | Supports Indian and worldwide product listings from Open Food Facts. |
| Basket analysis | Calculates product-level scores and a combined basket score, with rule-based healthier suggestions. |
| Responsive interface | Custom food-inspired dark brown, cream and orange design with responsive layouts. |

## System Architecture

The browser communicates with a modular Flask backend. AI and OCR are used for reading nutrition labels, while the scoring logic runs separately in Python. The product catalogue is fetched through a cache-aware Open Food Facts adapter.

```mermaid
flowchart TD
    U["User / web browser"] --> UI["NutriScanner interface"]
    UI --> SC["Live camera and label capture"]
    UI --> SB["Smart Basket and product search"]
    SC --> FL["Flask application · app.py"]
    SB --> BP["Smart Basket blueprint · smart_basket.py"]
    FL --> CV["OpenCV + Tesseract detection"]
    FL --> AI["Groq vision API"]
    FL --> OCR["Tesseract OCR fallback"]
    CV --> SC
    AI --> NS["Single-label nutrition scoring"]
    OCR --> NS
    NS --> UI
    BP --> OFF["Food API adapter · food_api.py"]
    OFF <--> CACHE[("RAM + SQLite catalogue cache")]
    OFF <--> EXT["Open Food Facts API"]
    BP --> SCORE["Basket scoring · basket_scoring.py"]
    BP -->|"Label photo when needed"| AI
    BP -->|"Label photo when needed"| OCR
    SCORE --> RULES["Rule-based review · alternatives.json"]
    SCORE --> SB
    RULES --> SB
    SB <--> LOCAL[("Browser localStorage")]
```

### 01 / Nutrition scanning pipeline

```mermaid
flowchart LR
    A["Camera frame"] --> B["Auto-detection or manual capture"]
    B --> C["Image decoding"]
    C --> D["Groq vision extraction"]
    D --> E{"Usable AI result?"}
    E -->|Yes| F["Extracted nutrient rows"]
    E -->|No| G["Tesseract OCR and parsing"]
    G --> F
    F --> H["Python nutrition scoring"]
    H --> I["Nutrients, score and classification"]
```

The AI reader extracts information from the captured label; the numerical nutrition score is calculated by the application rather than delegated to the AI model. Users should verify extracted values against the original packaging.

### 02 / Smart Basket analysis pipeline

```mermaid
flowchart TD
    A["Search or browse products"] --> B["Select products and quantities"]
    B --> C{"Usable digital nutrition data?"}
    C -->|Yes| D["Use Open Food Facts nutrient values"]
    C -->|Incomplete or unavailable| E["Try available nutrition-label photo"]
    E --> F["AI and OCR extraction"]
    D --> G["Normalise available nutrient values"]
    F --> G
    G --> H["Per-product score"]
    H --> I["Combined basket score"]
    I --> J["Nutritional review and healthier suggestions"]
```

When a label photo or complete nutrient data is unavailable, the application can report incomplete or unavailable analysis instead of inventing nutrition values.

## Performance Engineering

NutriScanner uses a cache-first catalogue workflow to reduce repeated external requests and keep category browsing responsive.

```mermaid
flowchart TD
    A["Select category or submit search"] --> B{"Cached results available?"}
    B -->|Yes| C["Render saved products"]
    B -->|No| D["Show loading skeleton"]
    C --> E{"Refresh required?"}
    E -->|No| F["Keep current products"]
    E -->|Yes| G["Controlled API refresh"]
    D --> G
    G --> H{"Request successful?"}
    H -->|Yes| I["Update cache and product grid"]
    H -->|Temporary failure| J["Respect rate limits and retry silently"]
    J -->|Recovered| I
    J -->|Retry budget exhausted| K{"Usable cached data?"}
    K -->|Yes| F
    K -->|No| L["Friendly unavailable state"]
```

| Technique | Purpose |
| :--- | :--- |
| Stale-while-revalidate | Display saved results before refreshing expired catalogue data. |
| Multi-layer caching | Reuse product records and category pages in browser storage, server memory and SQLite. |
| Request deduplication | Reduce repeated calls for the same catalogue request. |
| Rate-aware recovery | Use bounded retries and honour upstream retry timing where applicable. |
| Controlled prefetching | Warm selected categories during idle periods without fetching the entire catalogue. |
| Local autocomplete | Avoid making a remote product search on every keystroke. |
| Request cancellation and ordering | Prevent outdated category responses from replacing the current selection. |

These optimisations reduce external API dependence for cached queries. Uncached results still depend on upstream availability and network latency; persistent server caching depends on the hosting environment.

## Technology Stack

| Layer | Technologies | Responsibility |
| :--- | :--- | :--- |
| Frontend | HTML5, CSS3, JavaScript | Layout, product catalogue, interactive controls and result presentation |
| Browser APIs | MediaDevices, Canvas, Fetch, localStorage | Camera access, frame capture, API requests and local persistence |
| Backend | Python, Flask, Jinja templates | HTTP routes, catalogue integration and nutrition analysis orchestration |
| Computer vision | OpenCV, NumPy | Frame decoding, preprocessing and nutrition-label detection |
| Optical character recognition | Tesseract, pytesseract | Label text extraction and fallback processing |
| AI inference | Groq API | Vision-based nutrition-label reading |
| Product data | Open Food Facts API | Product metadata, available images and contributor-supplied nutrient values |
| Caching | SQLite, Python memory caches, JSON, browser localStorage | Reusing catalogue results, basket state and analysis outputs |
| Scoring | Custom Python algorithms | Deterministic nutrient normalisation, scoring and rule-based reviews |

## Project Structure

```text
NutriScanner/
├── app.py                 # Flask entry point and nutrition scanner
├── smart_basket.py        # Smart Basket routes and analysis orchestration
├── food_api.py            # Open Food Facts adapter and catalogue caching
├── basket_scoring.py      # Product/basket scoring and nutrition calculations
├── alternatives.json      # Rule-based healthier choice suggestions
├── requirements.txt       # Python dependencies
├── README.md              # Project documentation
├── templates/
│   └── basket.html         # Smart Basket page
└── static/                # May be public/static/ in Vercel configuration
    ├── brand.css
    ├── brand.js
    ├── scanner.css
    ├── basket/
    │   ├── basket.js
    │   └── basketnew.css
    └── assets/
        └── images/        # Food and branding assets
```

Runtime directories such as `basket_cache/`, `detect_debug/` and `__pycache__/` are not required in source control.

## Getting Started

### Prerequisites

- Python 3 and pip, with versions supported by the dependencies in `requirements.txt`.
- Git (optional if downloading the repository as a ZIP).
- The native [Tesseract OCR executable](https://tesseract-ocr.github.io/tessdoc/Installation.html) installed and available on `PATH` for automatic detection and OCR.
- A [Groq API key](https://console.groq.com/keys) for AI-assisted scanning.
- A modern browser with camera permissions enabled.

### 1. Get the source code

Clone this repository using its **Code → HTTPS** URL, or download the ZIP and open the project folder in your terminal.

### 2. Create a virtual environment and install dependencies

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 3. Configure the AI reader

Set the API key in the same terminal session used to start Flask.

**Windows (PowerShell)**

```powershell
$env:GROQ_API_KEY = "your_groq_api_key"
```

**macOS / Linux**

```bash
export GROQ_API_KEY="your_groq_api_key"
```

Check that the native OCR engine is installed:

```bash
tesseract --version
```

> [!IMPORTANT]
> Keep your API key out of source code and Git commits. Installing `pytesseract` alone does not install the Tesseract executable.

### 4. Launch NutriScanner

```bash
python app.py
```

Open **[http://127.0.0.1:5000](http://127.0.0.1:5000)** in your browser. Allow camera access when prompted, or navigate to `/basket` to explore Smart Basket.

## API Reference

| Method | Endpoint | Purpose |
| :---: | :--- | :--- |
| GET | `/` | Main landing page and scanner |
| POST | `/detect` | Locate a nutrition label in a camera frame |
| POST | `/scan` | Read a captured image and return nutrition insights |
| GET | `/basket` | Smart Basket interface |
| GET | `/api/basket/off/products` | Search and browse paginated catalogue results |
| GET | `/api/basket/off/product/<id>` | Retrieve an individual product |
| GET | `/api/basket/status` | Check analysis engine availability |
| POST | `/api/basket/analyse-product` | Analyse a selected product |
| POST | `/api/basket/analyse` | Analyse products and quantities in a basket |

## Deployment Notes

Vercel is a deployment target for the Flask application. A fully functioning deployment requires configuration of `GROQ_API_KEY`, writable runtime storage for caches and a compatible native Tesseract installation for OCR-dependent features.

- Use `opencv-python-headless` in server environments where native desktop GUI functions are not required.
- `OFF_CACHE_PATH` can point to writable SQLite storage (for example, `/tmp/basket_cache/off_catalogue_v1.sqlite3` on Vercel).
- The Smart Basket analysis cache also needs a writable directory; use `BASKET_CACHE_DIR` if the deployment version supports that setting, or configure the cache directory in `smart_basket.py` before deployment.
- Serverless `/tmp` storage is ephemeral. A persistent shared cache would require separate storage infrastructure.
- Camera access requires a secure context such as HTTPS or localhost.

Full cloud deployment and native OCR support depend on the runtime configuration.

## Roadmap

Potential future improvements, not claims of currently implemented features:

- Broader Indian product coverage through a locally indexed catalogue.
- Shared persistent caching across cloud instances.
- Further improvements to label detection latency and accuracy.
- Performance benchmarks and automated deployment regression tests.

## Data Sources & Limitations

- Packaged product information is provided by [Open Food Facts](https://world.openfoodfacts.org/), whose database is available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/). See [Open Food Facts terms of use](https://world.openfoodfacts.org/terms-of-use) for applicable data and image terms.
- Product entries are contributor-supplied and may be incomplete or outdated. Verify values against the actual packaging.
- AI and OCR can misread labels. Scores and suggestions are informational, not medical advice or a substitute for individual dietary guidance.
- The third-party data licence is separate from any licence chosen for this project's source code.

## Developers

<table align="center">
  <tr>
    <td align="center" width="50%">
      <strong>Aryan Dutta Purkayastha</strong><br/>
      <a href="https://www.linkedin.com/in/aryan-dutta/"><img alt="LinkedIn" src="https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge"></a>
      <a href="https://www.instagram.com/ary4.nn_/"><img alt="Instagram" src="https://img.shields.io/badge/Instagram-E4405F?style=for-the-badge&logo=instagram&logoColor=white"></a>
    </td>
    <td align="center" width="50%">
      <strong>Anahita Singh</strong><br/>
      <a href="https://www.linkedin.com/in/anahita-singh-629883371/"><img alt="LinkedIn" src="https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge"></a>
      <a href="https://www.instagram.com/anahitawho/"><img alt="Instagram" src="https://img.shields.io/badge/Instagram-E4405F?style=for-the-badge&logo=instagram&logoColor=white"></a>
    </td>
  </tr>
</table>

---

<div align="center">

**REAL FOOD. REAL FACTS.**

*The label is just the beginning.*

If you find NutriScanner useful, consider starring this repository.

</div>
