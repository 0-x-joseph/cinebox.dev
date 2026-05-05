from fastapi import FastAPI


app = FastAPI(
    title="CineSphere AI Service",
    version="0.1.0",
)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"service": "ai", "status": "ok"}
