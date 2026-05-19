import json
import os
from datetime import date, datetime
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

# -------------------------------
# Modelos de datos (Pydantic)
# -------------------------------
class Producto(BaseModel):
    id: str
    nombre: str
    precio: float
    stock: int
    categoria: str = "General"

class VentaItem(BaseModel):
    producto_id: str
    cantidad: int

class VentaRequest(BaseModel):
    items: List[VentaItem]

class VentaRegistro(BaseModel):
    id: str
    fecha: str
    items: List[dict]
    total: float

# -------------------------------
# Crear aplicación FastAPI
# -------------------------------
app = FastAPI(
    title="API de Inventario - Abarrotes",
    description="API para gestionar productos, ventas y stock. Documentación interactiva en /docs",
    version="1.0.0"
)

# -------------------------------
# Configurar CORS (permite cualquier origen)
# -------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -------------------------------
# Middleware para saltar pantalla de advertencia de ngrok
# -------------------------------
from starlette.middleware.base import BaseHTTPMiddleware

class NgrokSkipWarningMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers["ngrok-skip-browser-warning"] = "true"
        return response

app.add_middleware(NgrokSkipWarningMiddleware)

# -------------------------------
# Persistencia en archivos JSON
# -------------------------------
PRODUCTOS_FILE = "inventario_oxxo.json"
VENTAS_FILE = "ventas.json"

def cargar_productos() -> List[Producto]:
    if os.path.exists(PRODUCTOS_FILE):
        with open(PRODUCTOS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return [Producto(**p) for p in data]
    # Datos de ejemplo si el archivo no existe
    return [
        Producto(id="P001", nombre="Coca-Cola 600ml", precio=15.5, stock=120, categoria="Bebidas"),
        Producto(id="P002", nombre="Sabritas Original 45g", precio=18.0, stock=200, categoria="Snacks"),
        Producto(id="P003", nombre="Gansito Marinela", precio=12.0, stock=150, categoria="Dulces"),
    ]

def guardar_productos(productos: List[Producto]):
    with open(PRODUCTOS_FILE, "w", encoding="utf-8") as f:
        json.dump([p.dict() for p in productos], f, ensure_ascii=False, indent=4)

def cargar_ventas() -> List[VentaRegistro]:
    if os.path.exists(VENTAS_FILE):
        with open(VENTAS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return [VentaRegistro(**v) for v in data]
    return []

def guardar_ventas(ventas: List[VentaRegistro]):
    with open(VENTAS_FILE, "w", encoding="utf-8") as f:
        json.dump([v.dict() for v in ventas], f, ensure_ascii=False, indent=4)

# Cargar datos al iniciar
productos = cargar_productos()
ventas = cargar_ventas()

# -------------------------------
# Endpoints de productos
# -------------------------------
@app.get("/productos", summary="Obtener productos con filtros", tags=["Productos"])
def obtener_productos(
    search: Optional[str] = None,
    categoria: Optional[str] = None
):
    """
    Devuelve la lista de productos.
    - `search`: texto para buscar en el nombre (insensible a mayúsculas).
    - `categoria`: nombre exacto de la categoría (ej: 'Bebidas', 'Cigarros').
    """
    resultados = productos.copy()
    
    # Filtrar por búsqueda en nombre
    if search:
        search_lower = search.lower()
        resultados = [p for p in resultados if search_lower in p.nombre.lower()]
    
    # Filtrar por categoría exacta
    if categoria:
        resultados = [p for p in resultados if p.categoria == categoria]
    
    return resultados

@app.get("/productos/{producto_id}", summary="Obtener un producto por ID", tags=["Productos"])
def obtener_producto(producto_id: str):
    for p in productos:
        if p.id == producto_id:
            return p
    raise HTTPException(status_code=404, detail="Producto no encontrado")

@app.post("/productos", summary="Crear un nuevo producto", tags=["Productos"])
def crear_producto(producto: Producto):
    # Verificar que no exista otro con el mismo ID
    for p in productos:
        if p.id == producto.id:
            raise HTTPException(status_code=400, detail="Ya existe un producto con ese ID")
    productos.append(producto)
    guardar_productos(productos)
    return {"mensaje": "Producto creado", "producto": producto}

@app.put("/productos/{producto_id}", summary="Actualizar un producto existente", tags=["Productos"])
def actualizar_producto(producto_id: str, producto_actualizado: Producto):
    for idx, p in enumerate(productos):
        if p.id == producto_id:
            # No permitir cambiar el ID
            if producto_actualizado.id != producto_id:
                raise HTTPException(status_code=400, detail="No se puede cambiar el ID del producto")
            productos[idx] = producto_actualizado
            guardar_productos(productos)
            return {"mensaje": "Producto actualizado", "producto": producto_actualizado}
    raise HTTPException(status_code=404, detail="Producto no encontrado")

@app.delete("/productos/{producto_id}", summary="Eliminar un producto", tags=["Productos"])
def eliminar_producto(producto_id: str):
    for idx, p in enumerate(productos):
        if p.id == producto_id:
            del productos[idx]
            guardar_productos(productos)
            return {"mensaje": "Producto eliminado"}
    raise HTTPException(status_code=404, detail="Producto no encontrado")

@app.patch("/productos/{producto_id}/stock", summary="Ajustar stock (sumar o restar)", tags=["Productos"])
def ajustar_stock(producto_id: str, cambio: int = Query(..., description="Cantidad a sumar (positiva o negativa)")):
    for p in productos:
        if p.id == producto_id:
            nuevo_stock = p.stock + cambio
            if nuevo_stock < 0:
                raise HTTPException(status_code=400, detail="Stock insuficiente")
            p.stock = nuevo_stock
            guardar_productos(productos)
            return {"mensaje": "Stock actualizado", "nuevo_stock": nuevo_stock}
    raise HTTPException(status_code=404, detail="Producto no encontrado")

# -------------------------------
# Endpoints de ventas
# -------------------------------
@app.post("/ventas", summary="Registrar una venta", tags=["Ventas"])
def registrar_venta(venta: VentaRequest):
    global productos, ventas
    # Verificar stock suficiente
    for item in venta.items:
        prod = next((p for p in productos if p.id == item.producto_id), None)
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto {item.producto_id} no existe")
        if prod.stock < item.cantidad:
            raise HTTPException(status_code=400, detail=f"Stock insuficiente para {prod.nombre}")
    
    # Reducir stock y preparar registro
    items_registro = []
    total = 0.0
    for item in venta.items:
        prod = next(p for p in productos if p.id == item.producto_id)
        prod.stock -= item.cantidad
        items_registro.append({
            "producto_id": prod.id,
            "nombre": prod.nombre,
            "cantidad": item.cantidad,
            "precio_unitario": prod.precio
        })
        total += prod.precio * item.cantidad
    
    # Guardar cambios en productos
    guardar_productos(productos)
    
    # Crear registro de venta
    nueva_venta = VentaRegistro(
        id=f"V{len(ventas)+1}",
        fecha=datetime.now().isoformat(),
        items=items_registro,
        total=round(total, 2)
    )
    ventas.append(nueva_venta)
    guardar_ventas(ventas)
    
    return {"mensaje": "Venta registrada", "venta": nueva_venta}

# -------------------------------
# Endpoints de reportes y dashboard
# -------------------------------
@app.get("/dashboard/resumen", summary="Resumen para el dashboard", tags=["Reportes"])
def dashboard_resumen():
    total_productos = len(productos)
    stock_total = sum(p.stock for p in productos)
    
    # Ventas de hoy
    hoy = date.today().isoformat()
    ventas_hoy = [v for v in ventas if v.fecha.startswith(hoy)]
    ingresos_hoy = sum(v.total for v in ventas_hoy)
    
    # Productos más vendidos (top 5)
    conteo = {}
    for v in ventas:
        for item in v.items:
            pid = item["producto_id"]
            conteo[pid] = conteo.get(pid, 0) + item["cantidad"]
    top_productos = sorted(conteo.items(), key=lambda x: x[1], reverse=True)[:5]
    top_detalle = []
    for pid, cant in top_productos:
        prod = next((p for p in productos if p.id == pid), None)
        if prod:
            top_detalle.append({"id": pid, "nombre": prod.nombre, "vendidos": cant})
    
    # Productos con bajo stock (<10)
    bajo_stock = [p for p in productos if p.stock < 10]
    
    return {
        "total_productos": total_productos,
        "stock_total": stock_total,
        "ingresos_hoy": round(ingresos_hoy, 2),
        "top_productos": top_detalle,
        "productos_bajo_stock": bajo_stock
    }

@app.get("/reportes/ventas", summary="Reporte de ventas por fechas", tags=["Reportes"])
def reporte_ventas(fecha_inicio: Optional[str] = None, fecha_fin: Optional[str] = None):
    filtradas = ventas
    if fecha_inicio:
        filtradas = [v for v in filtradas if v.fecha >= fecha_inicio]
    if fecha_fin:
        filtradas = [v for v in filtradas if v.fecha <= fecha_fin]
    total_ventas = len(filtradas)
    ingresos = sum(v.total for v in filtradas)
    return {
        "ventas": filtradas,
        "resumen": {
            "total_ventas": total_ventas,
            "ingresos_totales": round(ingresos, 2)
        }
    }

# -------------------------------
# Punto de entrada para ejecutar directamente
# -------------------------------
if __name__ == "__main__":
    uvicorn.run("api_abarrotes:app", host="127.0.0.1", port=8000, reload=True)