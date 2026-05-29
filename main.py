from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
import os
import shutil
import uuid

import fitz  # PyMuPDF
import genanki
import json
import requests
from typing import List

import logging

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Anki-Tan API")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

@app.middleware("http")
async def log_requests(request: Request, call_next):
    logger.debug(f"Request: {request.method} {request.url}")
    try:
        response = await call_next(request)
        logger.debug(f"Response status: {response.status_code}")
        return response
    except Exception as e:
        logger.error(f"Request failed: {str(e)}", exc_info=True)
        raise e

# Setup directories
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
STATIC_DIR = os.path.join(BASE_DIR, "static")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "images"), exist_ok=True)

# Mount static files
if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Setup templates
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

# Anki Model Definition
ANKI_MODEL = genanki.Model(
  1607392319,
  'Anki-Tan Model',
  fields=[
    {'name': 'Question'},
    {'name': 'Answer'},
  ],
  templates=[
    {
      'name': 'Card 1',
      'qfmt': '{{Question}}',
      'afmt': '{{FrontSide}}<hr id="answer">{{Answer}}',
    },
  ])

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/upload")
async def handle_upload(
    request: Request,
    file: UploadFile = File(...),
    from_page: int = Form(...),
    to_page: int = Form(...),
    source_lang: str = Form(...),
    target_lang: str = Form(...)
):
    session_id = str(uuid.uuid4())
    file_path = os.path.join(UPLOAD_DIR, f"{session_id}_{file.filename}")
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    # 1. Extract text from PDF
    text_content = ""
    try:
        doc = fitz.open(file_path)
        # Adjusting to 0-based index
        start = max(0, from_page - 1)
        end = min(len(doc), to_page)
        
        for page_num in range(start, end):
            text_content += doc[page_num].get_text()
        doc.close()
    except Exception as e:
        return {"error": f"PDF processing error: {str(e)}"}

    # 2. Mock API call for translation/flashcard generation
    # In reality, this would call the user's API
    # For now, we'll split text into simple lines as mock cards
    lines = [line.strip() for line in text_content.split('\n') if len(line.strip()) > 10][:20]
    flashcards = []
    for line in lines:
        flashcards.append({
            "front": line,
            "back": f"[Translation of: {line}]" # Mock translation
        })

    # 3. Generate files
    base_name = f"ankitan_{session_id}"
    
    # .txt file
    txt_path = os.path.join(OUTPUT_DIR, f"{base_name}.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        for card in flashcards:
            f.write(f"{card['front']}\t{card['back']}\n")

    # .json file
    json_path = os.path.join(OUTPUT_DIR, f"{base_name}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(flashcards, f, ensure_ascii=False, indent=2)

    # .apkg file
    deck = genanki.Deck(2059400110, f"Anki-Tan Deck {session_id}")
    for card in flashcards:
        note = genanki.Note(model=ANKI_MODEL, fields=[card['front'], card['back']])
        deck.add_note(note)
    
    apkg_path = os.path.join(OUTPUT_DIR, f"{base_name}.apkg")
    genanki.Package(deck).write_to_file(apkg_path)

    return templates.TemplateResponse("results.html", {
        "request": request,
        "txt_file": f"/download/{base_name}.txt",
        "json_file": f"/download/{base_name}.json",
        "apkg_file": f"/download/{base_name}.apkg"
    })

@app.get("/download/{filename}")
async def download_file(filename: str):
    file_path = os.path.join(OUTPUT_DIR, filename)
    if os.path.exists(file_path):
        return FileResponse(path=file_path, filename=filename)
    return {"error": "File not found"}

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
