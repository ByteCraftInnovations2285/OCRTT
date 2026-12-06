import threading
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ocr_engine import extract

BASE = Path(__file__).parent
MAX_BYTES = 15 * 1024 * 1024   # 15 MB
ocr_lock = threading.Lock()    # EasyOCR chỉ xử lý 1 ảnh tại một thời điểm

app = FastAPI(title="OCR demo")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.post("/api/ocr")
def ocr(file: UploadFile = File(...)):
    data = file.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="File rỗng")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Ảnh quá lớn (tối đa 15 MB)")
    try:
        with ocr_lock:
            return extract(data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)