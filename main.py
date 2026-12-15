
from fastapi import FastAPI
from datetime import datetime, timezone

app = FastAPI(
    title="NEXUS API",
    description="Central backend of NEXUS",
    version="1.0.0"
)

@app.get("/")
def home():
    return {
        "name": "NEXUS",
        "status": "online",
        "message": "NEXUS backend is running"
    }

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

@app.get("/api/v1")
def api_info():
    return {
        "service": "NEXUS API",
        "version": "1.0.0",
        "modules": [
            "authentication",
            "users",
            "subscriptions",
            "payments",
            "vpn"
        ],
        "status": "development"
    }

@app.get("/api/v1/plans")
def plans():
    return {
        "currency": "XAF",
        "plans": [
            {"name": "Découverte", "price": 50},
            {"name": "Standard", "price": 500},
            {"name": "Premium", "price": 2500}
        ]
    }
