import calendar
import os
from datetime import datetime, timedelta
from xml.sax.saxutils import escape

from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect, text
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "monetum_prod_key_987654321_xyz")
app.permanent_session_lifetime = timedelta(days=30)
csrf = CSRFProtect(app)

db_url = os.environ.get("DATABASE_URL", "sqlite:///monetum.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif db_url.startswith("postgresql://") and not db_url.startswith("postgresql+psycopg2://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

MESES_ES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]


def avanzar_un_mes(fecha_str):
    """Suma un mes calendario a una fecha YYYY-MM-DD conservando el día (ajustado a fin de mes)."""
    if not fecha_str:
        return fecha_str
    try:
        dt = datetime.strptime(str(fecha_str).strip(), "%Y-%m-%d")
        anio = dt.year + (1 if dt.month == 12 else 0)
        mes = 1 if dt.month == 12 else dt.month + 1
        ultimo_dia = calendar.monthrange(anio, mes)[1]
        dia = min(dt.day, ultimo_dia)
        return f"{anio:04d}-{mes:02d}-{dia:02d}"
    except ValueError:
        return fecha_str


class Usuario(db.Model):
    __tablename__ = "usuarios"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(256), nullable=False)
    totp_secret = db.Column(db.String(32), nullable=True)
    two_fa_enabled = db.Column(db.Boolean, default=False)
    salario_mensual = db.Column(db.Float, default=2500000.0)
    meta_global_icono = db.Column(db.String(10), default="🗼")
    meta_global_nombre = db.Column(db.String(100), default="Mi Proyecto")
    meta_global_objetivo = db.Column(db.Float, default=1000000.0)
    meta_aporte_mensual = db.Column(db.Float, default=0.0)
    ahorro_acumulado = db.Column(db.Float, default=0.0)
    fecha_limite_mes = db.Column(db.String(10), nullable=True)
    moneda_activa = db.Column(db.String(5), default="COP")
    idioma = db.Column(db.String(5), default="es")
    modo_oscuro = db.Column(db.Boolean, default=True)


class Presupuesto(db.Model):
    __tablename__ = "presupuestos"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    categoria = db.Column(db.String(50), nullable=False)
    limite_sugerido = db.Column(db.Float, nullable=False)
    gasto_actual = db.Column(db.Float, default=0.0)
    meta_asignada = db.Column(db.String(50), nullable=True)
    tipo_gasto = db.Column(db.String(20), default="Fijo")
    fecha_limite = db.Column(db.String(10), nullable=True)


class Deuda(db.Model):
    __tablename__ = "deudas"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    nombre_deuda = db.Column(db.String(100), nullable=False)
    banco = db.Column(db.String(60), default="Personalizado")
    monto_total = db.Column(db.Float, nullable=False)
    abono_acumulado = db.Column(db.Float, default=0.0)
    tasa_interes = db.Column(db.Float, default=0.0)
    cuota_mensual = db.Column(db.Float, default=0.0)
    fecha_pago = db.Column(db.String(10), nullable=True)


class IngresoExtra(db.Model):
    __tablename__ = "ingresos_extras"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    concepto = db.Column(db.String(100), nullable=False)
    monto = db.Column(db.Float, nullable=False)


class MiniReto(db.Model):
    __tablename__ = "mini_retos"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    titulo = db.Column(db.String(100), nullable=False)
    meta_monto = db.Column(db.Float, nullable=False)
    ahorrado_monto = db.Column(db.Float, default=0.0)
    completado = db.Column(db.Boolean, default=False)


class HistorialMensual(db.Model):
    __tablename__ = "historial_mensual"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    periodo = db.Column(db.String(60), nullable=False)
    fecha_cierre = db.Column(db.String(20), nullable=False)
    ingresos_totales = db.Column(db.Float, default=0.0)
    presupuesto_total = db.Column(db.Float, default=0.0)
    gasto_total = db.Column(db.Float, default=0.0)
    gastos_hormiga = db.Column(db.Float, default=0.0)
    cuotas_deudas = db.Column(db.Float, default=0.0)
    aporte_meta = db.Column(db.Float, default=0.0)
    ahorro_acumulado = db.Column(db.Float, default=0.0)
    saldo_libre = db.Column(db.Float, default=0.0)


@app.after_request
def agregar_cabeceras_seguridad(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response


@app.route("/")
def login():
    if "usuario" in session:
        return redirect(url_for("panel_principal"))
    return render_template("login.html")


@app.route("/api/login", methods=["POST"])
@csrf.exempt
def procesar_login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", "")).strip()
    usuario = Usuario.query.filter_by(username=username).first()
    if not usuario:
        return jsonify({"success": False, "error": "Usuario no encontrado"}), 401

    password_valido = False
    if usuario.password.startswith(("scrypt:", "pbkdf2:")):
        password_valido = check_password_hash(usuario.password, password)
    elif usuario.password == password:
        password_valido = True
        usuario.password = generate_password_hash(password)
        db.session.commit()

    if not password_valido:
        return jsonify({"success": False, "error": "Contraseña incorrecta"}), 401

    session.permanent = True
    session["usuario"] = usuario.username
    return jsonify({"success": True, "redirect": url_for("panel_principal")})


@app.route("/api/logout", methods=["POST"])
@csrf.exempt
def cerrar_sesion_api():
    session.pop("usuario", None)
    return jsonify({"status": "ok", "redirect": url_for("login")})


@app.route("/logout")
def cerrar_sesion():
    session.pop("usuario", None)
    return redirect(url_for("login"))


@app.route("/panel")
def panel_principal():
    if "usuario" not in session:
        return redirect(url_for("login"))
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    if not usuario:
        session.pop("usuario", None)
        return redirect(url_for("login"))

    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).order_by(Presupuesto.id.asc()).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).order_by(Deuda.id.asc()).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).order_by(IngresoExtra.id.asc()).all()
    mini_retos = MiniReto.query.filter_by(usuario_id=usuario.id).order_by(MiniReto.id.asc()).all()
    historial = HistorialMensual.query.filter_by(usuario_id=usuario.id).order_by(HistorialMensual.id.desc()).all()

    return render_template(
        "index.html",
        usuario=usuario,
        presupuestos=presupuestos,
        deudas=deudas,
        ingresos_extras=ingresos_extras,
        mini_retos=mini_retos,
        historial=historial,
    )


@app.route("/api/actualizar-presupuesto", methods=["POST"])
@csrf.exempt
def actualizar_presupuesto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()

    cat = str(datos.get("categoria", "")).strip()
    if not cat:
        return jsonify({"error": "Categoría vacía"}), 400

    p_id = datos.get("id")
    p = None
    if p_id:
        p = Presupuesto.query.filter_by(usuario_id=usuario.id, id=p_id).first()
    if not p:
        p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=cat).first()

    limite = max(0.0, float(datos.get("limite", 0) or 0))
    gasto = max(0.0, float(datos.get("gasto_actual", 0) or 0))
    fecha_limite = str(datos.get("fecha_limite", "") or "").strip() or None

    if p:
        p.categoria = cat
        p.limite_sugerido = limite
        p.gasto_actual = gasto
        if "meta" in datos:
            p.meta_asignada = datos["meta"]
        if "tipo_gasto" in datos:
            p.tipo_gasto = datos["tipo_gasto"]
        if "fecha_limite" in datos:
            p.fecha_limite = fecha_limite
    else:
        p = Presupuesto(
            usuario_id=usuario.id,
            categoria=cat,
            limite_sugerido=limite,
            gasto_actual=gasto,
            meta_asignada=datos.get("meta", "🔘"),
            tipo_gasto=datos.get("tipo_gasto", "Fijo"),
            fecha_limite=fecha_limite,
        )
        db.session.add(p)

    db.session.commit()
    return jsonify({"status": "ok", "id": p.id})


@app.route("/api/eliminar-presupuesto", methods=["POST"])
@csrf.exempt
def eliminar_presupuesto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()

    p = None
    if datos.get("id"):
        p = Presupuesto.query.filter_by(usuario_id=usuario.id, id=datos["id"]).first()
    elif datos.get("categoria"):
        p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=datos["categoria"]).first()

    if p:
        db.session.delete(p)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/actualizar-deuda", methods=["POST"])
@csrf.exempt
def actualizar_deuda():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()

    d_id = datos.get("id")
    d = None
    if d_id:
        d = Deuda.query.filter_by(usuario_id=usuario.id, id=d_id).first()

    nombre = str(datos.get("nombre", "") or "").strip()
    if not d and not nombre:
        return jsonify({"error": "Nombre requerido"}), 400
    if not d:
        d = Deuda.query.filter_by(usuario_id=usuario.id, nombre_deuda=nombre).first()

    if d:
        if nombre:
            d.nombre_deuda = nombre
        if "banco" in datos:
            d.banco = str(datos.get("banco") or "Personalizado").strip() or "Personalizado"
        if "monto" in datos:
            d.monto_total = max(0.0, float(datos.get("monto", 0) or 0))
        if "abonado" in datos:
            d.abono_acumulado = max(0.0, float(datos.get("abonado", 0) or 0))
        if "interes" in datos:
            d.tasa_interes = max(0.0, float(datos.get("interes", 0) or 0))
        if "cuota" in datos:
            d.cuota_mensual = max(0.0, float(datos.get("cuota", 0) or 0))
        if "fecha_pago" in datos:
            d.fecha_pago = str(datos.get("fecha_pago", "") or "").strip() or None
    else:
        d = Deuda(
            usuario_id=usuario.id,
            nombre_deuda=nombre,
            banco=str(datos.get("banco") or "Personalizado").strip() or "Personalizado",
            monto_total=max(0.0, float(datos.get("monto", 0) or 0)),
            abono_acumulado=max(0.0, float(datos.get("abonado", 0) or 0)),
            tasa_interes=max(0.0, float(datos.get("interes", 0) or 0)),
            cuota_mensual=max(0.0, float(datos.get("cuota", 0) or 0)),
            fecha_pago=str(datos.get("fecha_pago", "") or "").strip() or None,
        )
        db.session.add(d)

    db.session.commit()
    return jsonify({"status": "ok", "id": d.id})


@app.route("/api/abonar-deuda", methods=["POST"])
@csrf.exempt
def abonar_deuda():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    deuda_id = datos.get("id")
    monto = float(datos.get("monto", 0) or 0)

    d = Deuda.query.filter_by(usuario_id=usuario.id, id=deuda_id).first()
    if d and monto > 0:
        actual = d.abono_acumulado or 0.0
        d.abono_acumulado = min(d.monto_total, actual + monto)
        db.session.commit()
        return jsonify({"status": "ok", "nuevo_abono": d.abono_acumulado})
    return jsonify({"status": "error", "error": "Crédito no encontrado o monto inválido"}), 400


@app.route("/api/eliminar-deuda", methods=["POST"])
@csrf.exempt
def eliminar_deuda():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    d = None
    if datos.get("id"):
        d = Deuda.query.filter_by(usuario_id=usuario.id, id=datos["id"]).first()
    elif datos.get("nombre"):
        d = Deuda.query.filter_by(usuario_id=usuario.id, nombre_deuda=datos["nombre"]).first()
    if d:
        db.session.delete(d)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/agregar-ingreso-extra", methods=["POST"])
@csrf.exempt
def agregar_ingreso_extra():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    concepto = str(datos.get("concepto", "") or "").strip()
    monto = float(datos.get("monto", 0) or 0)
    if concepto and monto > 0:
        ie = IngresoExtra(usuario_id=usuario.id, concepto=concepto, monto=monto)
        db.session.add(ie)
        db.session.commit()
        return jsonify({"status": "ok", "id": ie.id})
    return jsonify({"status": "error", "error": "Datos inválidos"}), 400


@app.route("/api/editar-ingreso-extra", methods=["POST"])
@csrf.exempt
def editar_ingreso_extra():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    ie = IngresoExtra.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    concepto = str(datos.get("concepto", "") or "").strip()
    monto = float(datos.get("monto", 0) or 0)
    if ie and concepto and monto > 0:
        ie.concepto = concepto
        ie.monto = monto
        db.session.commit()
        return jsonify({"status": "ok"})
    return jsonify({"status": "error", "error": "Datos inválidos"}), 400


@app.route("/api/eliminar-ingreso-extra", methods=["POST"])
@csrf.exempt
def eliminar_ingreso_extra():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    ie = IngresoExtra.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    if ie:
        db.session.delete(ie)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/crear-mini-reto", methods=["POST"])
@csrf.exempt
def crear_mini_reto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    titulo = str(datos.get("titulo", "") or "").strip()
    meta_monto = float(datos.get("meta_monto", 0) or 0)
    if titulo and meta_monto > 0:
        mr = MiniReto(usuario_id=usuario.id, titulo=titulo, meta_monto=meta_monto)
        db.session.add(mr)
        db.session.commit()
        return jsonify({"status": "ok", "id": mr.id})
    return jsonify({"status": "error", "error": "Datos inválidos"}), 400


@app.route("/api/editar-mini-reto", methods=["POST"])
@csrf.exempt
def editar_mini_reto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    if not reto:
        return jsonify({"
