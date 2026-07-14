import os

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from datetime import datetime
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI()

class OrderRequest(BaseModel):
    customer_name: str = Field(min_length=1)
    phone: str = ""
    address: str = ""
    line_user_id: str = ""
    total_amount: float = Field(ge=0)
    status: str = "待確認"

LINE_CHANNEL_ID = os.getenv("LINE_CHANNEL_ID")
LINE_CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET")
LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")

RAGIC_API_KEY = os.getenv("RAGIC_API_KEY")
RAGIC_PRODUCT_URL = os.getenv("RAGIC_PRODUCT_URL")
RAGIC_ORDER_URL = os.getenv("RAGIC_ORDER_URL")


def ragic_headers() -> dict[str, str]:
    if not RAGIC_API_KEY:
        raise RuntimeError("尚未設定 RAGIC_API_KEY")

    return {
        "Authorization": f"Basic {RAGIC_API_KEY}",
        "Content-Type": "application/json",
    }


@app.get("/")
def home():
    return {
        "message": "LINE Bot 後端啟動成功",
        "channel_id_loaded": bool(LINE_CHANNEL_ID),
        "channel_secret_loaded": bool(LINE_CHANNEL_SECRET),
        "access_token_loaded": bool(LINE_CHANNEL_ACCESS_TOKEN),
        "ragic_api_key_loaded": bool(RAGIC_API_KEY),
        "ragic_product_url_loaded": bool(RAGIC_PRODUCT_URL),
    }


@app.get("/api/products")
async def get_products():
    if not RAGIC_PRODUCT_URL:
        raise HTTPException(
            status_code=500,
            detail="尚未設定 RAGIC_PRODUCT_URL",
        )

    params = {
        "api": "",
        "v": "3",
    }

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            RAGIC_PRODUCT_URL,
            headers=ragic_headers(),
            params=params,
        )

    if response.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"Ragic 查詢失敗：{response.text}",
        )

    raw_data = response.json()
    products = []

    # Ragic 通常回傳以 record ID 為 key 的物件
    if isinstance(raw_data, dict):
        records = raw_data.items()
    elif isinstance(raw_data, list):
        records = enumerate(raw_data)
    else:
        raise HTTPException(
            status_code=502,
            detail="Ragic 回傳格式不正確",
        )

    for record_id, record in records:
        if not isinstance(record, dict):
            continue

        products.append({
            "recordId": str(record_id),

            "productNo": (
                record.get("1031201")
                or record.get("商品編號")
                or ""
            ),

            "productName": (
                record.get("1031202")
                or record.get("商品名稱")
                or ""
            ),

            "price": (
                record.get("1031203")
                or record.get("單價")
                or 0
            ),

            "stock": (
                record.get("1031204")
                or record.get("庫存量")
                or 0
            ),

            "productStatus": (
                record.get("1031224")
                or record.get("商品狀態")
                or ""
            ),
        })

    return products


@app.post("/api/orders")
async def create_order(order: OrderRequest):
    if not RAGIC_ORDER_URL:
        raise HTTPException(
            status_code=500,
            detail="尚未設定 RAGIC_ORDER_URL",
        )

    ragic_data = {
        # 以下欄位 ID 要換成你的訂單總表實際欄位 ID
        "1031301": order.customer_name,
        "1031302": datetime.now().strftime("%Y/%m/%d %H:%M"),
        "1031303": order.total_amount,
        "1031304": order.status,
        "1031305": order.line_user_id,
        "1031306": order.phone,
        "1031307": order.address,
    }

    params = {
        "api": "",
        "v": "3",
        "doDefaultValue": "true",
        "doFormula": "true",
    }

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                RAGIC_ORDER_URL,
                headers=ragic_headers(),
                params=params,
                json=ragic_data,
            )

        response.raise_for_status()

        return {
            "success": True,
            "message": "訂單已寫入 Ragic",
            "ragic": response.json(),
        }

    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                f"Ragic 新增訂單失敗："
                f"{exc.response.status_code} "
                f"{exc.response.text}"
            ),
        ) from exc

    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"無法連線到 Ragic：{str(exc)}",
        ) from exc


@app.post("/api/line/webhook")
async def line_webhook(request: Request):
    body = await request.body()
    print("收到 LINE Webhook：", body.decode("utf-8"))

    return Response(status_code=200)