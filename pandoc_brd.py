# Install Pandoc and LaTeX tools
!apt-get update
!apt-get install -y pandoc texlive texlive-xetex texlive-fonts-recommended

# Install Google API and FastAPI support
!pip install fastapi uvicorn nest-asyncio pyngrok google-api-python-client google-auth

from fastapi import FastAPI, Body, HTTPException
from pydantic import BaseModel
from typing import List, Union
import uvicorn, threading, nest_asyncio
import subprocess, tempfile, os, shutil, uuid
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

app = FastAPI()

SERVICE_ACCOUNT_FILE = "n8n_service_account.json"
TEMPLATE_DOCX = "Template.docx"
FOLDER_ID = "1jGpH_zRyhK07BC-W-ZoXhC7KleBX1gER"

class DocumentInput(BaseModel):
    title: str
    business_cycle: str
    output: str

class BRDRequest(BaseModel):
    documents: List[DocumentInput]

def auth_drive(scopes):
    credentials = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=scopes
    )
    return build("drive", "v3", credentials=credentials)

def save_markdown(text: str) -> str:
    td = tempfile.mkdtemp(prefix="brd_")
    md_path = os.path.join(td, f"{uuid.uuid4().hex}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(text)
    return md_path  # we’ll delete the whole temp dir later

def convert_to_docx(md_path: str) -> str:
    docx_path = md_path[:-3] + ".docx"
    cmd = ["pandoc", md_path, "-o", docx_path]
    if os.path.exists(TEMPLATE_DOCX):
        cmd += ["--reference-doc", TEMPLATE_DOCX]
    subprocess.run(cmd, check=True)
    return docx_path

def upload_and_convert(docx_file: str, title: str, business_cycle: str) -> str:
    drive = auth_drive(["https://www.googleapis.com/auth/drive"])
    media = MediaFileUpload(
        docx_file,
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    file_metadata = {
        "name": f"{title}_{business_cycle}_v1.0",
        "mimeType": "application/vnd.google-apps.document",
        "parents": [FOLDER_ID],
    }
    res = drive.files().create(
        body=file_metadata,
        media_body=media,
        fields="id, webViewLink",
        supportsAllDrives=True,
    ).execute()
    return res["webViewLink"]

@app.post("/generate")
def generate_multiple_brd(
    payload: Union[BRDRequest, List[DocumentInput], DocumentInput] = Body(...)
):
    docs = payload.documents if isinstance(payload, BRDRequest) else (
        [payload] if isinstance(payload, DocumentInput) else payload
    )

    results = []
    for i, doc in enumerate(docs):
        md_path = None
        try:
            md_path = save_markdown(doc.output)
            docx_file = convert_to_docx(md_path)
            url = upload_and_convert(docx_file, doc.title, doc.business_cycle)
            results.append({
                "status": "success",
                "doc_title": doc.title,
                "business_cycle": doc.business_cycle,
                "url": url
            })
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"index={i}: {e}")
        finally:
            if md_path:
                shutil.rmtree(os.path.dirname(md_path), ignore_errors=True)

    return {"results": results}

nest_asyncio.apply()
def run(): uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
threading.Thread(target=run, daemon=True).start()
