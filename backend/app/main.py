from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import ingest, outbox, quotes

app = FastAPI(title=settings.app_name)
app.include_router(ingest.router)
app.include_router(quotes.router)
app.include_router(outbox.router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def read_root():
    return {"message": "Robby Project API is running"}


@app.get("/health")
def health_check():
    return {"status": "ok"}
