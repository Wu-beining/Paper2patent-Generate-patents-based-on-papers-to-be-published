from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="Auto-Patent Architect API", version="1.0.0")
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
TEMP_DIR = BASE_DIR / "temp"
SAMPLES_DIR = BASE_DIR / "samples"

# CORS - must be added before routes
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Ensure output directories exist regardless of the process cwd.
for directory in (TEMP_DIR, OUTPUT_DIR, SAMPLES_DIR):
    directory.mkdir(parents=True, exist_ok=True)

# Mount static files for output access
app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR)), name="output")

# Import and include router
from api.routes import router
app.include_router(router, prefix="/api")

@app.get("/")
def read_root():
    return {"message": "Auto-Patent Architect API is running", "version": "1.0.0"}
