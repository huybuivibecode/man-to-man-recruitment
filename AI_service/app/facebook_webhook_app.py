from fastapi import FastAPI

from app.api.routes import facebook_webhook_router


# Dedicated public surface. Do not mount internal APIs or static administration UI here.
app = FastAPI(title="Man To Man Facebook Webhook", docs_url=None, redoc_url=None)
app.include_router(facebook_webhook_router, prefix="/api/v1")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "facebook-webhook"}
