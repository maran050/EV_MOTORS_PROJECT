from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import APP_NAME, BASE_DIR
from app.routers import admin, auth_routes, orders, shop
from database.seed import ensure_db_ready


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_db_ready()
    yield


app = FastAPI(title=APP_NAME, lifespan=lifespan)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

app.include_router(shop.router)
app.include_router(auth_routes.router)
app.include_router(orders.router)
app.include_router(admin.router)
