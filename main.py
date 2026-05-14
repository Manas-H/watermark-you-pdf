from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.requests import Request

import fitz
import re
import uuid
import zipfile
from pathlib import Path

app = FastAPI()

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
MAX_UPLOAD_SIZE = 25 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf"}

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.mount("/outputs", StaticFiles(directory=str(OUTPUT_DIR)), name="outputs")


def secure_filename(filename: str) -> str:
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)
    return filename.strip("._-") or "file"


@app.get("/")
async def home(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="index.html"
    )


@app.post("/watermark")
async def watermark_pdf(

    files: list[UploadFile] = File(...),

    text: str = Form(...),

    fontsize: int = Form(...),

    rotation: int = Form(...),

    opacity: float = Form(...),

    color: str = Form(...),

    mode: str = Form(...),

    spacing_x: int = Form(...),

    spacing_y: int = Form(...)
):

    batch_id = uuid.uuid4().hex
    batch_upload_dir = UPLOAD_DIR / batch_id
    batch_output_dir = OUTPUT_DIR / batch_id
    batch_upload_dir.mkdir(parents=True, exist_ok=True)
    batch_output_dir.mkdir(parents=True, exist_ok=True)

    zip_filename = f"{batch_id}.zip"
    zip_path = OUTPUT_DIR / zip_filename

    generated_files = []
    preview_url = None

    # HEX -> RGB
    hex_color = color.lstrip("#")

    r = int(hex_color[0:2], 16) / 255
    g = int(hex_color[2:4], 16) / 255
    b = int(hex_color[4:6], 16) / 255

    # LOOP THROUGH ALL PDFs
    for index, file in enumerate(files):

        clean_name = secure_filename(Path(file.filename).stem)
        if not clean_name:
            clean_name = "document"

        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only PDF files are supported")

        input_path = batch_upload_dir / f"{uuid.uuid4().hex}{file_ext}"
        output_filename = f"{clean_name}_{uuid.uuid4().hex[:12]}_watermarked{file_ext}"
        output_path = batch_output_dir / output_filename

        file_bytes = await file.read()
        if len(file_bytes) > MAX_UPLOAD_SIZE:
            raise HTTPException(status_code=413, detail="PDF is too large")

        input_path.write_bytes(file_bytes)

        try:
            doc = fitz.open(str(input_path))
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF") from exc

        # PROCESS PAGES
        for page in doc:

            rect = page.rect

            # SINGLE WATERMARK
            if mode == "single":

                center_x = rect.width / 2
                center_y = rect.height / 2

                page.insert_text(

                    fitz.Point(
                        center_x,
                        center_y
                    ),

                    text,

                    fontsize=fontsize,

                    color=(r, g, b),

                    fill_opacity=opacity,

                    morph=(
                        fitz.Point(
                            center_x,
                            center_y
                        ),

                        fitz.Matrix(
                            1,
                            1
                        ).prerotate(rotation)
                    ),

                    overlay=True
                )

            # FULL PAGE WATERMARK
            else:

                step_x = fontsize * spacing_x
                step_y = fontsize * spacing_y

                start_x = -300
                start_y = -300

                end_x = int(rect.width) + 300
                end_y = int(rect.height) + 300

                for x in range(
                    start_x,
                    end_x,
                    step_x
                ):

                    for y in range(
                        start_y,
                        end_y,
                        step_y
                    ):

                        page.insert_text(

                            fitz.Point(x, y),

                            text,

                            fontsize=fontsize,

                            color=(r, g, b),

                            fill_opacity=opacity,

                            morph=(
                                fitz.Point(x, y),

                                fitz.Matrix(
                                    1,
                                    1
                                ).prerotate(rotation)
                            ),

                            overlay=True
                        )

        # SAVE WATERMARKED PDF
        doc.save(output_path)

        doc.close()

        generated_files.append(output_path)

        if index == 0:
            preview_url = f"/outputs/{batch_id}/{output_filename}"

    # CREATE ZIP FILE
    with zipfile.ZipFile(
        zip_path,
        "w",
        zipfile.ZIP_DEFLATED
    ) as zipf:

        for file_path in generated_files:
            zipf.write(str(file_path), arcname=file_path.name)

    # RESPONSE
    return JSONResponse({
        "preview_url": preview_url,
        "zip_url": f"/outputs/{zip_filename}",
        "zip_filename": f"watermarked_pdfs_{batch_id}.zip",
    })