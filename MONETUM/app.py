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


def parse_int(val):
    try:
        s = str(val).strip()
        return int(s) if s else None
    except (ValueError, TypeError):
        return None


def parse_float(val, default=0.0):
    try:
        if val is None or str(val).strip() == "":
            return default
        return float(val)
    except (ValueError, TypeError):
        return default


class Usuario(db.Model):
    __tablename__ = "usuarios"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(256), nullable=False)
    es_admin = db.Column(db.Boolean, default=False)
    activo = db.Column(db.Boolean, default=True)
    totp_secret = db.Column(db.String(32), nullable=True)
    two_fa_enabled = db.Column(db.Boolean, default=False)
    salario_mensual = db.Column(db.Float, default=0.0)
    meta_global_icono = db.Column(db.String(10), default="🗼")
    meta_global_nombre = db.Column(db.String(100), default="Mi Proyecto")
    meta_global_objetivo = db.Column(db.Float, default=1000000.0)
    meta_aporte_mensual = db.Column(db.Float, default=0.0)
    ahorro_acumulado = db.Column(db.Float, default=0.0)
    moneda_activa = db.Column(db.String(5), default="COP")
    idioma = db.Column(db.String(5), default="es")
    modo_oscuro = db.Column(db.Boolean, default=True)
    fecha_limite_mes = db.Column(db.String(10), nullable=True)
    tema_color_1 = db.Column(db.String(20), default="#8a7cfb")
    tema_color_2 = db.Column(db.String(20), default="#6c5ce7")
    tema_combinar = db.Column(db.Boolean, default=False)
    tema_fondo = db.Column(db.String(20), default="#0b0f19")
    login_fondo = db.Column(db.String(30), default="#0b0f19")
    ultimo_acceso = db.Column(db.String(30), nullable=True)
    total_ingresos_sesion = db.Column(db.Integer, default=0)


class Cuenta(db.Model):
    __tablename__ = "cuentas"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    nombre = db.Column(db.String(80), nullable=False)
    tipo = db.Column(db.String(30), default="Banco")
    saldo = db.Column(db.Float, default=0.0)
    icono = db.Column(db.String(10), default="🏦")


class Meta(db.Model):
    __tablename__ = "metas"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    icono = db.Column(db.String(10), default="🎯")
    nombre = db.Column(db.String(100), nullable=False)
    objetivo = db.Column(db.Float, default=1000000.0)
    aporte_mensual = db.Column(db.Float, default=0.0)
    ahorrado = db.Column(db.Float, default=0.0)


class Presupuesto(db.Model):
    __tablename__ = "presupuestos"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    categoria = db.Column(db.String(50), nullable=False)
    limite_sugerido = db.Column(db.Float, nullable=False)
    gasto_actual = db.Column(db.Float, default=0.0)
    meta_asignada = db.Column(db.String(50), nullable=True)
    tipo_gasto = db.Column(db.String(20), default="Fijo")
    dia_pago = db.Column(db.Integer, nullable=True)
    pagado_mes = db.Column(db.Boolean, default=False)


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
    dia_pago = db.Column(db.Integer, nullable=True)
    pagado_mes = db.Column(db.Boolean, default=False)


class IngresoExtra(db.Model):
    __tablename__ = "ingresos_extras"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    concepto = db.Column(db.String(100), nullable=False)
    monto = db.Column(db.Float, nullable=False)
    cuenta_id = db.Column(db.Integer, nullable=True)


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
    periodo = db.Column(db.String(40), nullable=False)
    fecha_cierre = db.Column(db.String(20), nullable=False)
    ingresos_totales = db.Column(db.Float, default=0.0)
    total_presupuesto = db.Column(db.Float, default=0.0)
    total_gastado = db.Column(db.Float, default=0.0)
    total_deudas = db.Column(db.Float, default=0.0)
    aporte_meta = db.Column(db.Float, default=0.0)
    saldo_libre = db.Column(db.Float, default=0.0)


class GastoDiario(db.Model):
    __tablename__ = "gastos_diarios"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    categoria = db.Column(db.String(50), nullable=False)
    descripcion = db.Column(db.String(120), nullable=False)
    monto = db.Column(db.Float, nullable=False)
    fecha = db.Column(db.String(20), nullable=False)
    cuenta_id = db.Column(db.Integer, nullable=True)


def obtener_usuario_actual():
    if "usuario" not in session:
        return None
    u = Usuario.query.filter_by(username=session["usuario"]).first()
    if not u or u.activo is False:
        session.pop("usuario", None)
        return None
    return u


def es_superadmin(usuario):
    return bool(usuario and usuario.username == "demonik" and usuario.es_admin)


def obtener_metricas_uso_usuario(u):
    pres = Presupuesto.query.filter_by(usuario_id=u.id).all()
    deus = Deuda.query.filter_by(usuario_id=u.id).all()
    ctas = Cuenta.query.filter_by(usuario_id=u.id).all()
    mets = Meta.query.filter_by(usuario_id=u.id).all()
    exts = IngresoExtra.query.filter_by(usuario_id=u.id).all()
    rets = MiniReto.query.filter_by(usuario_id=u.id).all()
    gds = GastoDiario.query.filter_by(usuario_id=u.id).count()
    hist = HistorialMensual.query.filter_by(usuario_id=u.id).count()

    sal_tot = (u.salario_mensual or 0.0) + sum((e.monto or 0.0) for e in exts)
    fijos = sum(max(p.limite_sugerido or 0.0, p.gasto_actual or 0.0) for p in pres if (p.tipo_gasto or "Fijo") == "Fijo")
    deseos = sum(max(p.limite_sugerido or 0.0, p.gasto_actual or 0.0) for p in pres if (p.tipo_gasto or "Fijo") != "Fijo")
    cuotas = sum((d.cuota_mensual or 0.0) for d in deus if ((d.monto_total or 0.0) - (d.abono_acumulado or 0.0)) > 0)
    ap_meta = (u.meta_aporte_mensual or 0.0) + sum((m.aporte_mensual or 0.0) for m in mets)

    nec = fijos + cuotas
    libre = sal_tot - nec - deseos - ap_meta
    aho = max(0.0, ap_meta + max(0.0, libre))

    if sal_tot > 0:
        p_n = (nec / sal_tot) * 100.0
        p_d = (deseos / sal_tot) * 100.0
        p_a = (aho / sal_tot) * 100.0
        score = 100.0
        if p_n > 50.0:
            score -= min(40.0, (p_n - 50.0) * 1.4)
        if p_d > 30.0:
            score -= min(30.0, (p_d - 30.0) * 1.4)
        if p_a < 20.0:
            score -= min(35.0, (20.0 - p_a) * 1.75)
        if libre < 0:
            score -= 20.0
        score = max(0, min(100, int(round(score))))
    else:
        score = 0

    registros_tot = len(ctas) + len(pres) + len(deus) + gds + len(rets) + hist + len(mets)
    if registros_tot == 0 and (u.total_ingresos_sesion or 0) == 0:
        calificacion = "Sin actividad"
        nivel = "gris"
    elif sal_tot <= 0 or registros_tot < 2:
        calificacion = "Iniciando"
        nivel = "amarillo"
    elif score >= 80:
        calificacion = "Lo hace excelente"
        nivel = "verde"
    elif score >= 55:
        calificacion = "Uso saludable"
        nivel = "amarillo"
    else:
        calificacion = "Necesita ajuste"
        nivel = "rojo"

    return {
        "id": u.id,
        "username": u.username,
        "activo": bool(u.activo is not False),
        "ultimo_acceso": u.ultimo_acceso or "Nunca",
        "sesiones": u.total_ingresos_sesion or 0,
        "cuentas": len(ctas),
        "categorias": len(pres),
        "gastos_diarios": gds,
        "creditos": len(deus),
        "retos": len(rets),
        "cierres": hist,
        "score": score,
        "calificacion": calificacion,
        "nivel": nivel,
        "moneda": u.moneda_activa or "COP",
    }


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
    admin = Usuario.query.filter_by(username="demonik").first()
    login_bg = (admin.login_fondo if admin and admin.login_fondo else "#0b0f19")
    accent = (admin.tema_color_1 if admin and admin.tema_color_1 else "#8a7cfb")
    return render_template("login.html", login_fondo=login_bg, login_accent=accent)


@app.route("/api/login", methods=["POST"])
@csrf.exempt
def procesar_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    usuario = Usuario.query.filter_by(username=username).first()
    if not usuario:
        return jsonify({"success": False, "error": "Usuario no encontrado"}), 401
    if usuario.activo is False:
        return jsonify({"success": False, "error": "Tu usuario está desactivado"}), 403

    password_valido = False
    if usuario.password.startswith(("scrypt:", "pbkdf2:")):
        password_valido = check_password_hash(usuario.password, password)
    elif usuario.password == password:
        password_valido = True
        usuario.password = generate_password_hash(password)

    if not password_valido:
        return jsonify({"success": False, "error": "Contraseña incorrecta"}), 401

    usuario.ultimo_acceso = datetime.now().strftime("%Y-%m-%d %H:%M")
    usuario.total_ingresos_sesion = (usuario.total_ingresos_sesion or 0) + 1
    db.session.commit()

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
    usuario = obtener_usuario_actual()
    if not usuario:
        return redirect(url_for("login"))

    cuentas = Cuenta.query.filter_by(usuario_id=usuario.id).order_by(Cuenta.id.asc()).all()
    metas = Meta.query.filter_by(usuario_id=usuario.id).order_by(Meta.id.asc()).all()
    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()
    mini_retos = MiniReto.query.filter_by(usuario_id=usuario.id).all()
    historial = HistorialMensual.query.filter_by(usuario_id=usuario.id).order_by(HistorialMensual.id.desc()).all()
    gastos_diarios = GastoDiario.query.filter_by(usuario_id=usuario.id).order_by(GastoDiario.id.desc()).limit(250).all()
    cuentas_map = {c.id: c.nombre for c in cuentas}

    es_demonik = es_superadmin(usuario)
    usuarios_stats = []
    if es_demonik:
        otros = Usuario.query.filter(Usuario.username != "demonik").order_by(Usuario.id.asc()).all()
        usuarios_stats = [obtener_metricas_uso_usuario(u) for u in otros]

    return render_template(
        "index.html",
        usuario=usuario,
        es_demonik=es_demonik,
        usuarios_stats=usuarios_stats,
        cuentas=cuentas,
        metas=metas,
        cuentas_map=cuentas_map,
        presupuestos=presupuestos,
        deudas=deudas,
        ingresos_extras=ingresos_extras,
        mini_retos=mini_retos,
        historial=historial,
        gastos_diarios=gastos_diarios,
    )


# ====== METAS MÚLTIPLES ======
@app.route("/api/guardar-meta", methods=["POST"])
@csrf.exempt
def guardar_meta_extra():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    mid = parse_int(datos.get("id"))
    nombre = (datos.get("nombre") or "").strip()
    icono = (datos.get("icono") or "🎯").strip()
    objetivo = max(1.0, parse_float(datos.get("objetivo"), 0.0))
    aporte = max(0.0, parse_float(datos.get("aporte_mensual"), 0.0))
    ahorrado = max(0.0, parse_float(datos.get("ahorrado"), 0.0))

    if not nombre:
        return jsonify({"error": "Nombre de meta requerido"}), 400

    m = Meta.query.filter_by(usuario_id=usuario.id, id=mid).first() if mid else None
    if m:
        m.icono = icono
        m.nombre = nombre
        m.objetivo = objetivo
        m.aporte_mensual = aporte
        m.ahorrado = ahorrado
    else:
        db.session.add(
            Meta(
                usuario_id=usuario.id,
                icono=icono,
                nombre=nombre,
                objetivo=objetivo,
                aporte_mensual=aporte,
                ahorrado=ahorrado,
            )
        )
    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/mover-meta", methods=["POST"])
@csrf.exempt
def mover_meta_extra():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    mid = parse_int(datos.get("id"))
    monto = parse_float(datos.get("monto"), 0.0)
    m = Meta.query.filter_by(usuario_id=usuario.id, id=mid).first() if mid else None
    if not m:
        return jsonify({"error": "Meta no encontrada"}), 404
    m.ahorrado = max(0.0, (m.ahorrado or 0.0) + monto)
    db.session.commit()
    return jsonify({"status": "ok", "nuevo_ahorrado": m.ahorrado})


@app.route("/api/eliminar-meta", methods=["POST"])
@csrf.exempt
def eliminar_meta_extra():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    mid = parse_int(datos.get("id"))
    m = Meta.query.filter_by(usuario_id=usuario.id, id=mid).first() if mid else None
    if m:
        db.session.delete(m)
        db.session.commit()
    return jsonify({"status": "ok"})


# ====== REPORTE PDF IMPRIMIBLE / COMPARTIBLE ======
@app.route("/api/reporte-pdf")
def reporte_pdf():
    usuario = obtener_usuario_actual()
    if not usuario:
        return redirect(url_for("login"))

    cuentas = Cuenta.query.filter_by(usuario_id=usuario.id).order_by(Cuenta.id.asc()).all()
    metas = Meta.query.filter_by(usuario_id=usuario.id).order_by(Meta.id.asc()).all()
    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()

    mon = usuario.moneda_activa or "COP"
    sim = "€" if mon == "EUR" else "$"

    def fm(v):
        return f"{sim}{int(round(float(v or 0))):,} {mon}".replace(",", ".")

    total_extras = sum((e.monto or 0.0) for e in ingresos_extras)
    ingresos_tot = (usuario.salario_mensual or 0.0) + total_extras
    total_cartera = sum(max(p.limite_sugerido or 0.0, p.gasto_actual or 0.0) for p in presupuestos)
    total_gastado = sum((p.gasto_actual or 0.0) for p in presupuestos)
    total_deudas = sum((d.cuota_mensual or 0.0) for d in deudas if ((d.monto_total or 0.0) - (d.abono_acumulado or 0.0)) > 0)
    total_metas_ap = (usuario.meta_aporte_mensual or 0.0) + sum((m.aporte_mensual or 0.0) for m in metas)
    saldo_libre = ingresos_tot - total_cartera - total_deudas - total_metas_ap
    total_cuentas = sum((c.saldo or 0.0) for c in cuentas)

    f_cuentas = "".join(
        f"<tr><td>{escape(c.nombre)}</td><td>{escape(c.tipo or '')}</td><td class='num'>{fm(c.saldo)}</td></tr>"
        for c in cuentas
    ) or "<tr><td colspan='3' class='muted'>Sin cuentas registradas</td></tr>"

    f_cartera = "".join(
        f"<tr><td>{escape(p.categoria)}</td><td>{escape(p.tipo_gasto or 'Fijo')}</td><td class='num'>{fm(p.limite_sugerido)}</td><td class='num'>{fm(p.gasto_actual)}</td><td>{'SÍ' if p.pagado_mes else 'NO'}</td></tr>"
        for p in presupuestos
    ) or "<tr><td colspan='5' class='muted'>Sin categorías registradas</td></tr>"

    f_deudas = "".join(
        f"<tr><td>{escape(d.nombre_deuda)}</td><td>{escape(d.banco or 'Personalizado')}</td><td class='num'>{fm(max(0.0, (d.monto_total or 0.0) - (d.abono_acumulado or 0.0)))}</td><td class='num'>{fm(d.cuota_mensual)}</td></tr>"
        for d in deudas
    ) or "<tr><td colspan='4' class='muted'>Sin créditos activos</td></tr>"

    filas_metas_list = [
        f"<tr><td>{escape(usuario.meta_global_nombre or 'Meta Principal')} (Principal)</td><td class='num'>{fm(usuario.ahorro_acumulado)}</td><td class='num'>{fm(usuario.meta_global_objetivo)}</td><td class='num'>{fm(usuario.meta_aporte_mensual)}</td></tr>"
    ]
    for m in metas:
        filas_metas_list.append(
            f"<tr><td>{escape(m.nombre)}</td><td class='num'>{fm(m.ahorrado)}</td><td class='num'>{fm(m.objetivo)}</td><td class='num'>{fm(m.aporte_mensual)}</td></tr>"
        )
    f_metas = "".join(filas_metas_list)

    fecha_hoy = datetime.now().strftime("%Y-%m-%d %H:%M")
    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>MONETUM - Resumen PDF ({escape(usuario.username)})</title>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<style>
*{{box-sizing:border-box}}
body{{font-family:'Segoe UI',Arial,sans-serif;background:#f3f4f6;color:#111827;margin:0;padding:18px}}
.sheet{{max-width:780px;margin:auto;background:#fff;border-radius:12px;padding:24px;box-shadow:0 6px 24px rgba(0,0,0,.1)}}
.top{{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #6c5ce7;padding-bottom:12px;margin-bottom:16px;gap:10px;flex-wrap:wrap}}
h1{{margin:0;font-size:20px;color:#4f46e5}}
.meta{{font-size:12px;color:#6b7280}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:18px}}
.kpi{{background:#f9fafb;border:1px solid #e5e7eb;border-radius:8px;padding:10px;text-align:center}}
.kpi small{{display:block;font-size:11px;color:#6b7280}}
.kpi b{{font-size:14px;color:#111827}}
.ok{{color:#16a34a!important}}.err{{color:#dc2626!important}}
h2{{font-size:13px;text-transform:uppercase;color:#374151;margin:16px 0 6px;border-left:4px solid #6c5ce7;padding-left:8px}}
table{{width:100%;border-collapse:collapse;font-size:12px;margin-bottom:10px}}
th,td{{border:1px solid #e5e7eb;padding:7px 8px;text-align:left}}
th{{background:#1f2937;color:#fff;font-size:11px}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.muted{{text-align:center;color:#9ca3af}}
.bar-actions{{display:flex;gap:8px;justify-content:flex-end;margin-bottom:14px}}
.btn{{background:#4f46e5;color:#fff;border:none;padding:9px 14px;border-radius:8px;font-weight:700;cursor:pointer;font-size:12.5px}}
.btn-back{{background:#374151;color:#fff;text-decoration:none;padding:9px 14px;border-radius:8px;font-weight:700;font-size:12.5px}}
@media print{{
  body{{background:#fff;padding:0}}
  .sheet{{box-shadow:none;padding:8px}}
  .bar-actions{{display:none}}
}}
</style>
</head>
<body>
<div class="sheet">
  <div class="bar-actions">
    <a class="btn-back" href="/panel">← Volver</a>
    <button class="btn" onclick="window.print()">🖨️ Guardar como PDF / Imprimir</button>
  </div>
  <div class="top">
    <div>
      <h1>MONETUM — Resumen Financiero</h1>
      <div class="meta">Usuario: <b>{escape(usuario.username)}</b> · Moneda: <b>{mon}</b></div>
    </div>
    <div class="meta">Generado: {fecha_hoy}</div>
  </div>
  <div class="grid">
    <div class="kpi"><small>Ingresos Totales</small><b>{fm(ingresos_tot)}</b></div>
    <div class="kpi"><small>Presupuesto / Gastado</small><b>{fm(total_gastado)} / {fm(total_cartera)}</b></div>
    <div class="kpi"><small>Cuotas Créditos</small><b class="err">{fm(total_deudas)}</b></div>
    <div class="kpi"><small>Aportes a Metas</small><b>{fm(total_metas_ap)}</b></div>
    <div class="kpi"><small>Total en Cuentas</small><b class="{'ok' if total_cuentas >= 0 else 'err'}">{fm(total_cuentas)}</b></div>
    <div class="kpi"><small>Saldo Libre Mensual</small><b class="{'ok' if saldo_libre >= 0 else 'err'}">{fm(saldo_libre)}</b></div>
  </div>
  <h2>🏦 Cuentas y Billeteras</h2>
  <table><thead><tr><th>Cuenta</th><th>Tipo</th><th class="num">Saldo</th></tr></thead><tbody>{f_cuentas}</tbody></table>
  <h2>🎯 Metas y Proyectos</h2>
  <table><thead><tr><th>Meta</th><th class="num">Ahorrado</th><th class="num">Objetivo</th><th class="num">Aporte/Mes</th></tr></thead><tbody>{f_metas}</tbody></table>
  <h2>📊 Presupuesto (Cartera)</h2>
  <table><thead><tr><th>Categoría</th><th>Tipo</th><th class="num">Límite</th><th class="num">Gastado</th><th>Pagado</th></tr></thead><tbody>{f_cartera}</tbody></table>
  <h2>💳 Créditos Activos</h2>
  <table><thead><tr><th>Crédito</th><th>Banco</th><th class="num">Saldo Pendiente</th><th class="num">Cuota/Mes</th></tr></thead><tbody>{f_deudas}</tbody></table>
</div>
</body>
</html>"""
    return Response(html, mimetype="text/html")


# ====== ADMINISTRACIÓN DE USUARIOS Y REPORTE DE USO (EXCLUSIVO DEMONIK) ======
@app.route("/api/admin/crear-usuario", methods=["POST"])
@csrf.exempt
def admin_crear_usuario():
    usuario = obtener_usuario_actual()
    if not es_superadmin(usuario):
        return jsonify({"error": "Acceso denegado"}), 403
    datos = request.get_json(silent=True) or {}
    nuevo_user = (datos.get("username") or "").strip()
    nueva_pass = (datos.get("password") or "").strip()

    if len(nuevo_user) < 3 or len(nueva_pass) < 4:
        return jsonify({"error": "Usuario (mín. 3 letras) y contraseña (mín. 4) requeridos"}), 400
    if nuevo_user.lower() == "demonik":
        return jsonify({"error": "Ese nombre de usuario está reservado"}), 400
    if Usuario.query.filter_by(username=nuevo_user).first():
        return jsonify({"error": "Ya existe un usuario con ese nombre"}), 400

    db.session.add(
        Usuario(
            username=nuevo_user,
            password=generate_password_hash(nueva_pass),
            es_admin=False,
            activo=True,
            salario_mensual=0.0,
            meta_global_nombre="Mi Meta",
            meta_global_objetivo=1000000.0,
            meta_aporte_mensual=0.0,
            ahorro_acumulado=0.0,
            moneda_activa="COP",
            modo_oscuro=True,
            tema_color_1="#8a7cfb",
            tema_color_2="#6c5ce7",
            tema_combinar=False,
            tema_fondo="#0b0f19",
            login_fondo="#0b0f19",
            total_ingresos_sesion=0,
        )
    )
    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/admin/actualizar-usuario", methods=["POST"])
@csrf.exempt
def admin_actualizar_usuario():
    usuario = obtener_usuario_actual()
    if not es_superadmin(usuario):
        return jsonify({"error": "Acceso denegado"}), 403
    datos = request.get_json(silent=True) or {}
    uid = parse_int(datos.get("id"))
    target = Usuario.query.filter_by(id=uid).first() if uid else None
    if not target or target.username == "demonik":
        return jsonify({"error": "Usuario no válido"}), 404

    if "activo" in datos:
        target.activo = bool(datos["activo"])
    if datos.get("password") and len(datos["password"].strip()) >= 4:
        target.password = generate_password_hash(datos["password"].strip())
    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/admin/eliminar-usuario", methods=["POST"])
@csrf.exempt
def admin_eliminar_usuario():
    usuario = obtener_usuario_actual()
    if not es_superadmin(usuario):
        return jsonify({"error": "Acceso denegado"}), 403
    datos = request.get_json(silent=True) or {}
    uid = parse_int(datos.get("id"))
    target = Usuario.query.filter_by(id=uid).first() if uid else None
    if not target or target.username == "demonik":
        return jsonify({"error": "Usuario no válido"}), 404

    GastoDiario.query.filter_by(usuario_id=target.id).delete()
    HistorialMensual.query.filter_by(usuario_id=target.id).delete()
    MiniReto.query.filter_by(usuario_id=target.id).delete()
    IngresoExtra.query.filter_by(usuario_id=target.id).delete()
    Deuda.query.filter_by(usuario_id=target.id).delete()
    Presupuesto.query.filter_by(usuario_id=target.id).delete()
    Meta.query.filter_by(usuario_id=target.id).delete()
    Cuenta.query.filter_by(usuario_id=target.id).delete()
    db.session.delete(target)
    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/admin/exportar-usuarios")
def admin_exportar_usuarios():
    usuario = obtener_usuario_actual()
    if not es_superadmin(usuario):
        return redirect(url_for("panel_principal"))

    otros = Usuario.query.filter(Usuario.username != "demonik").order_by(Usuario.id.asc()).all()
    metricas = [obtener_metricas_uso_usuario(u) for u in otros]

    def c_txt(val, st="Default"):
        return f'<Cell ss:StyleID="{st}"><Data ss:Type="String">{escape(str(val))}</Data></Cell>'

    def c_num(val, st="Num"):
        return f'<Cell ss:StyleID="{st}"><Data ss:Type="Number">{int(val or 0)}</Data></Cell>'

    filas = [
        "<Row>"
        + c_txt("Usuario", "Header")
        + c_txt("Estado", "Header")
        + c_txt("Último Acceso", "Header")
        + c_txt("Sesiones", "Header")
        + c_txt("Cuentas", "Header")
        + c_txt("Categorías", "Header")
        + c_txt("Gastos Diarios", "Header")
        + c_txt("Créditos", "Header")
        + c_txt("Retos", "Header")
        + c_txt("Meses Cerrados", "Header")
        + c_txt("Salud 50/30/20", "Header")
        + c_txt("Evaluación de Uso", "Header")
        + "</Row>"
    ]
    for m in metricas:
        st_eval = "Verde" if m["nivel"] == "verde" else ("Amarillo" if m["nivel"] == "amarillo" else ("Rojo" if m["nivel"] == "rojo" else "Default"))
        filas.append(
            "<Row>"
            + c_txt(m["username"])
            + c_txt("Activo" if m["activo"] else "Bloqueado", "Verde" if m["activo"] else "Rojo")
            + c_txt(m["ultimo_acceso"])
            + c_num(m["sesiones"])
            + c_num(m["cuentas"])
            + c_num(m["categorias"])
            + c_num(m["gastos_diarios"])
            + c_num(m["creditos"])
            + c_num(m["retos"])
            + c_num(m["cierres"])
            + c_txt(f"{m['score']}/100", st_eval)
            + c_txt(m["calificacion"], st_eval)
            + "</Row>"
        )

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Styles>
  <Style ss:ID="Default"><Font ss:FontName="Calibri" ss:Size="11"/></Style>
  <Style ss:ID="Header"><Font ss:FontName="Calibri" ss:Size="11" ss:Bold="1" ss:Color="#FFFFFF"/><Interior ss:Color="#1F2937" ss:Pattern="Solid"/></Style>
  <Style ss:ID="Num"><NumberFormat ss:Format="#,##0"/></Style>
  <Style ss:ID="Verde"><Font ss:Bold="1" ss:Color="#14532D"/><Interior ss:Color="#BBF7D0" ss:Pattern="Solid"/></Style>
  <Style ss:ID="Amarillo"><Font ss:Bold="1" ss:Color="#713F12"/><Interior ss:Color="#FEF08A" ss:Pattern="Solid"/></Style>
  <Style ss:ID="Rojo"><Font ss:Bold="1" ss:Color="#7F1D1D"/><Interior ss:Color="#FECACA" ss:Pattern="Solid"/></Style>
 </Styles>
 <Worksheet ss:Name="Uso_Perfiles"><Table>{''.join(filas)}</Table></Worksheet>
</Workbook>"""

    fecha_str = datetime.now().strftime("%Y%m%d")
    return Response(
        xml,
        mimetype="application/vnd.ms-excel",
        headers={"Content-Disposition": f"attachment; filename=MONETUM_Uso_Usuarios_{fecha_str}.xls"},
    )


# ====== PERSONALIZACIÓN DE TEMA, COLORES Y FONDO LOGIN ======
@app.route("/api/actualizar-tema", methods=["POST"])
@csrf.exempt
def actualizar_tema():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    if datos.get("reset"):
        usuario.tema_color_1 = "#8a7cfb"
        usuario.tema_color_2 = "#6c5ce7"
        usuario.tema_combinar = False
        usuario.tema_fondo = "#0b0f19"
        usuario.login_fondo = "#0b0f19"
    else:
        if datos.get("tema_color_1"):
            usuario.tema_color_1 = str(datos["tema_color_1"])[:20]
        if datos.get("tema_color_2"):
            usuario.tema_color_2 = str(datos["tema_color_2"])[:20]
        if "tema_combinar" in datos:
            usuario.tema_combinar = bool(datos["tema_combinar"])
        if datos.get("tema_fondo"):
            usuario.tema_fondo = str(datos["tema_fondo"])[:20]
        if datos.get("login_fondo"):
            usuario.login_fondo = str(datos["login_fondo"])[:30]
        if "modo_oscuro" in datos:
            usuario.modo_oscuro = bool(datos["modo_oscuro"])
    db.session.commit()
    return jsonify({
        "status": "ok",
        "tema_color_1": usuario.tema_color_1,
        "tema_color_2": usuario.tema_color_2,
        "tema_combinar": usuario.tema_combinar,
        "tema_fondo": usuario.tema_fondo,
        "login_fondo": usuario.login_fondo,
    })


# ====== CUENTAS Y BILLETERAS ======
@app.route("/api/guardar-cuenta", methods=["POST"])
@csrf.exempt
def guardar_cuenta():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    nombre = (datos.get("nombre") or "").strip()
    tipo = (datos.get("tipo") or "Banco").strip()
    icono = (datos.get("icono") or "🏦").strip()
    saldo = parse_float(datos.get("saldo"), 0.0)
    cuenta_id = parse_int(datos.get("id"))

    if not nombre:
        return jsonify({"error": "Nombre requerido"}), 400

    c = Cuenta.query.filter_by(usuario_id=usuario.id, id=cuenta_id).first() if cuenta_id else None
    if c:
        c.nombre = nombre
        c.tipo = tipo
        c.saldo = saldo
        c.icono = icono
    else:
        db.session.add(Cuenta(usuario_id=usuario.id, nombre=nombre, tipo=tipo, saldo=saldo, icono=icono))
    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/eliminar-cuenta", methods=["POST"])
@csrf.exempt
def eliminar_cuenta():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    cid = parse_int(datos.get("id"))
    c = Cuenta.query.filter_by(usuario_id=usuario.id, id=cid).first() if cid else None
    if c:
        db.session.delete(c)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/transferir-cuenta", methods=["POST"])
@csrf.exempt
def transferir_cuenta():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    origen_id = parse_int(datos.get("origen_id"))
    destino_id = parse_int(datos.get("destino_id"))
    monto = parse_float(datos.get("monto"), 0.0)

    if not origen_id or not destino_id or origen_id == destino_id or monto <= 0:
        return jsonify({"error": "Selecciona dos cuentas distintas y un monto válido"}), 400

    origen = Cuenta.query.filter_by(usuario_id=usuario.id, id=origen_id).first()
    destino = Cuenta.query.filter_by(usuario_id=usuario.id, id=destino_id).first()
    if not origen or not destino:
        return jsonify({"error": "Cuenta no encontrada"}), 404

    origen.saldo = (origen.saldo or 0.0) - monto
    destino.saldo = (destino.saldo or 0.0) + monto
    db.session.commit()
    return jsonify({"status": "ok"})


# ====== CHECKLIST PAGADO DEL MES ======
@app.route("/api/toggle-pagado-presupuesto", methods=["POST"])
@csrf.exempt
def toggle_pagado_presupuesto():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    cat = (datos.get("categoria") or "").strip()
    pagado = bool(datos.get("pagado", False))
    p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=cat).first()
    if p:
        p.pagado_mes = pagado
        db.session.commit()
    return jsonify({"status": "ok", "pagado": pagado})


@app.route("/api/toggle-pagado-deuda", methods=["POST"])
@csrf.exempt
def toggle_pagado_deuda():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    deuda_id = parse_int(datos.get("id"))
    pagado = bool(datos.get("pagado", False))
    d = Deuda.query.filter_by(usuario_id=usuario.id, id=deuda_id).first() if deuda_id else None
    if d:
        d.pagado_mes = pagado
        db.session.commit()
    return jsonify({"status": "ok", "pagado": pagado})


# ====== GASTOS RÁPIDOS ======
@app.route("/api/registrar-gasto-rapido", methods=["POST"])
@csrf.exempt
def registrar_gasto_rapido():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}

    categoria = (datos.get("categoria") or "").strip()
    descripcion = (datos.get("descripcion") or "").strip()
    monto = parse_float(datos.get("monto"), 0.0)
    fecha = (datos.get("fecha") or datetime.now().strftime("%Y-%m-%d")).strip()
    cuenta_id = parse_int(datos.get("cuenta_id"))

    if not categoria or not descripcion or monto <= 0:
        return jsonify({"error": "Completa categoría, descripción y monto válido"}), 400

    if cuenta_id:
        c = Cuenta.query.filter_by(usuario_id=usuario.id, id=cuenta_id).first()
        if c:
            c.saldo = (c.saldo or 0.0) - monto
        else:
            cuenta_id = None

    db.session.add(
        GastoDiario(
            usuario_id=usuario.id,
            categoria=categoria,
            descripcion=descripcion,
            monto=monto,
            fecha=fecha,
            cuenta_id=cuenta_id,
        )
    )

    p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=categoria).first()
    if p:
        p.gasto_actual = (p.gasto_actual or 0.0) + monto
    else:
        db.session.add(
            Presupuesto(
                usuario_id=usuario.id,
                categoria=categoria,
                limite_sugerido=monto,
                gasto_actual=monto,
                meta_asignada="⚡",
                tipo_gasto="Hormiga",
            )
        )

    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/eliminar-gasto-rapido", methods=["POST"])
@csrf.exempt
def eliminar_gasto_rapido():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    gid = parse_int(datos.get("id"))
    gd = GastoDiario.query.filter_by(usuario_id=usuario.id, id=gid).first() if gid else None
    if gd:
        p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=gd.categoria).first()
        if p:
            p.gasto_actual = max(0.0, (p.gasto_actual or 0.0) - (gd.monto or 0.0))
        if gd.cuenta_id:
            c = Cuenta.query.filter_by(usuario_id=usuario.id, id=gd.cuenta_id).first()
            if c:
                c.saldo = (c.saldo or 0.0) + (gd.monto or 0.0)
        db.session.delete(gd)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/cerrar-mes", methods=["POST"])
@csrf.exempt
def cerrar_mes():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}

    periodo = (datos.get("periodo") or datetime.now().strftime("%Y-%m")).strip()
    fecha_cierre = (datos.get("fecha_cierre") or datetime.now().strftime("%Y-%m-%d")).strip()
    reiniciar_gastos = bool(datos.get("reiniciar_gastos", True))

    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()
    metas = Meta.query.filter_by(usuario_id=usuario.id).all()

    total_extras = sum(ie.monto or 0.0 for ie in ingresos_extras)
    ingresos_totales = (usuario.salario_mensual or 0.0) + total_extras
    total_presupuesto = sum(max(p.limite_sugerido or 0.0, p.gasto_actual or 0.0) for p in presupuestos)
    total_gastado = sum(p.gasto_actual or 0.0 for p in presupuestos)
    total_deudas = sum(
        (d.cuota_mensual or 0.0) for d in deudas if ((d.monto_total or 0.0) - (d.abono_acumulado or 0.0)) > 0
    )
    aporte_meta = (usuario.meta_aporte_mensual or 0.0) + sum((m.aporte_mensual or 0.0) for m in metas)
    saldo_libre = ingresos_totales - total_presupuesto - total_deudas - aporte_meta

    db.session.add(
        HistorialMensual(
            usuario_id=usuario.id,
            periodo=periodo,
            fecha_cierre=fecha_cierre,
            ingresos_totales=ingresos_totales,
            total_presupuesto=total_presupuesto,
            total_gastado=total_gastado,
            total_deudas=total_deudas,
            aporte_meta=aporte_meta,
            saldo_libre=saldo_libre,
        )
    )

    if reiniciar_gastos:
        for p in presupuestos:
            p.gasto_actual = 0.0
            p.pagado_mes = False
        for d in deudas:
            d.pagado_mes = False
        GastoDiario.query.filter_by(usuario_id=usuario.id).delete()

    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/eliminar-historial", methods=["POST"])
@csrf.exempt
def eliminar_historial():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    hid = parse_int(datos.get("id"))
    h = HistorialMensual.query.filter_by(usuario_id=usuario.id, id=hid).first() if hid else None
    if h:
        db.session.delete(h)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/exportar-excel")
def exportar_excel():
    usuario = obtener_usuario_actual()
    if not usuario:
        return redirect(url_for("login"))

    cuentas = Cuenta.query.filter_by(usuario_id=usuario.id).all()
    metas = Meta.query.filter_by(usuario_id=usuario.id).all()
    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()
    historial = HistorialMensual.query.filter_by(usuario_id=usuario.id).order_by(HistorialMensual.id.desc()).all()
    gastos_diarios = GastoDiario.query.filter_by(usuario_id=usuario.id).order_by(GastoDiario.id.desc()).all()

    total_extras = sum(ie.monto or 0.0 for ie in ingresos_extras)
    ingresos_totales = (usuario.salario_mensual or 0.0) + total_extras
    total_cartera = sum(max(p.limite_sugerido or 0.0, p.gasto_actual or 0.0) for p in presupuestos)
    total_gastado = sum(p.gasto_actual or 0.0 for p in presupuestos)
    total_cuotas = sum(
        (d.cuota_mensual or 0.0) for d in deudas if ((d.monto_total or 0.0) - (d.abono_acumulado or 0.0)) > 0
    )
    aporte_meta = (usuario.meta_aporte_mensual or 0.0) + sum((m.aporte_mensual or 0.0) for m in metas)
    saldo_libre = ingresos_totales - total_cartera - total_cuotas - aporte_meta

    def celda_txt(val, style="Default"):
        return f'<Cell ss:StyleID="{style}"><Data ss:Type="String">{escape(str(val))}</Data></Cell>'

    def celda_num(val, style="Num"):
        return f'<Cell ss:StyleID="{style}"><Data ss:Type="Number">{round(float(val or 0), 2)}</Data></Cell>'

    filas_cartera = [
        "<Row>"
        + celda_txt("Categoría", "Header")
        + celda_txt("Tipo", "Header")
        + celda_txt("Límite Mensual", "Header")
        + celda_txt("Gasto Actual", "Header")
        + celda_txt("Día Pago", "Header")
        + celda_txt("Pagado Mes", "Header")
        + celda_txt("% Uso", "Header")
        + "</Row>"
    ]
    for p in presupuestos:
        lim = p.limite_sugerido or 0.0
        gas = p.gasto_actual or 0.0
        pct = (gas / lim * 100.0) if lim > 0 else (100.0 if gas > 0 else 0.0)
        st = "Rojo" if pct >= 90 else ("Amarillo" if pct >= 70 else "Verde")
        filas_cartera.append(
            "<Row>"
            + celda_txt(p.categoria)
            + celda_txt(p.tipo_gasto or "Fijo")
            + celda_num(lim)
            + celda_num(gas)
            + celda_txt(f"Día {p.dia_pago}" if p.dia_pago else "—")
            + celda_txt("SÍ" if p.pagado_mes else "NO", "Verde" if p.pagado_mes else "Amarillo")
            + celda_txt(f"{pct:.1f}%", st)
            + "</Row>"
        )

    filas_cuentas = [
        "<Row>" + celda_txt("Cuenta", "Header") + celda_txt("Tipo", "Header") + celda_txt("Saldo", "Header") + "</Row>"
    ]
    for c in cuentas:
        filas_cuentas.append(
            "<Row>"
            + celda_txt(c.nombre)
            + celda_txt(c.tipo)
            + celda_num(c.saldo, "Verde" if (c.saldo or 0) >= 0 else "Rojo")
            + "</Row>"
        )

    filas_metas = [
        "<Row>"
        + celda_txt("Meta", "Header")
        + celda_txt("Ahorrado", "Header")
        + celda_txt("Objetivo", "Header")
        + celda_txt("Aporte Mensual", "Header")
        + "</Row>",
        "<Row>"
        + celda_txt(f"{usuario.meta_global_nombre or 'Meta Principal'} (Principal)")
        + celda_num(usuario.ahorro_acumulado)
        + celda_num(usuario.meta_global_objetivo)
        + celda_num(usuario.meta_aporte_mensual)
        + "</Row>",
    ]
    for m in metas:
        filas_metas.append(
            "<Row>"
            + celda_txt(m.nombre)
            + celda_num(m.ahorrado)
            + celda_num(m.objetivo)
            + celda_num(m.aporte_mensual)
            + "</Row>"
        )

    filas_resumen = [
        "<Row>" + celda_txt("Concepto", "Header") + celda_txt("Valor", "Header") + "</Row>",
        "<Row>" + celda_txt("Salario Base") + celda_num(usuario.salario_mensual) + "</Row>",
        "<Row>" + celda_txt("Ingresos Extras") + celda_num(total_extras) + "</Row>",
        "<Row>" + celda_txt("Total Ingresos", "Header") + celda_num(ingresos_totales, "Header") + "</Row>",
        "<Row>" + celda_txt("Presupuesto Cartera") + celda_num(total_cartera) + "</Row>",
        "<Row>" + celda_txt("Gasto Real Ejecutado") + celda_num(total_gastado) + "</Row>",
        "<Row>" + celda_txt("Cuotas de Créditos") + celda_num(total_cuotas) + "</Row>",
        "<Row>" + celda_txt("Aportes a Metas") + celda_num(aporte_meta) + "</Row>",
        "<Row>"
        + celda_txt("Saldo Libre", "Verde" if saldo_libre >= 0 else "Rojo")
        + celda_num(saldo_libre, "Verde" if saldo_libre >= 0 else "Rojo")
        + "</Row>",
    ]

    filas_creditos = [
        "<Row>"
        + celda_txt("Crédito", "Header")
        + celda_txt("Banco", "Header")
        + celda_txt("Total", "Header")
        + celda_txt("Pendiente", "Header")
        + celda_txt("Cuota", "Header")
        + celda_txt("Pagado", "Header")
        + "</Row>"
    ]
    for d in deudas:
        rest = max(0.0, (d.monto_total or 0.0) - (d.abono_acumulado or 0.0))
        filas_creditos.append(
            "<Row>"
            + celda_txt(d.nombre_deuda)
            + celda_txt(d.banco or "Personalizado")
            + celda_num(d.monto_total)
            + celda_num(rest)
            + celda_num(d.cuota_mensual)
            + celda_txt("SÍ" if d.pagado_mes else "NO")
            + "</Row>"
        )

    filas_historial = [
        "<Row>"
        + celda_txt("Periodo", "Header")
        + celda_txt("Fecha", "Header")
        + celda_txt("Ingresos", "Header")
        + celda_txt("Gastado", "Header")
        + celda_txt("Saldo Libre", "Header")
        + "</Row>"
    ]
    for h in historial:
        filas_historial.append(
            "<Row>"
            + celda_txt(h.periodo)
            + celda_txt(h.fecha_cierre)
            + celda_num(h.ingresos_totales)
            + celda_num(h.total_gastado)
            + celda_num(h.saldo_libre)
            + "</Row>"
        )

    filas_bitacora = [
        "<Row>"
        + celda_txt("Fecha", "Header")
        + celda_txt("Categoría", "Header")
        + celda_txt("Descripción", "Header")
        + celda_txt("Monto", "Header")
        + "</Row>"
    ]
    for gd in gastos_diarios:
        filas_bitacora.append(
            "<Row>"
            + celda_txt(gd.fecha)
            + celda_txt(gd.categoria)
            + celda_txt(gd.descripcion)
            + celda_num(gd.monto)
            + "</Row>"
        )

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
 <Styles>
  <Style ss:ID="Default"><Font ss:FontName="Calibri" ss:Size="11"/></Style>
  <Style ss:ID="Header"><Font ss:FontName="Calibri" ss:Size="11" ss:Bold="1" ss:Color="#FFFFFF"/><Interior ss:Color="#1F2937" ss:Pattern="Solid"/></Style>
  <Style ss:ID="Num"><NumberFormat ss:Format="#,##0"/></Style>
  <Style ss:ID="Verde"><Font ss:Bold="1" ss:Color="#14532D"/><Interior ss:Color="#BBF7D0" ss:Pattern="Solid"/></Style>
  <Style ss:ID="Amarillo"><Font ss:Bold="1" ss:Color="#713F12"/><Interior ss:Color="#FEF08A" ss:Pattern="Solid"/></Style>
  <Style ss:ID="Rojo"><Font ss:Bold="1" ss:Color="#7F1D1D"/><Interior ss:Color="#FECACA" ss:Pattern="Solid"/></Style>
 </Styles>
 <Worksheet ss:Name="Cartera"><Table>{''.join(filas_cartera)}</Table></Worksheet>
 <Worksheet ss:Name="Cuentas"><Table>{''.join(filas_cuentas)}</Table></Worksheet>
 <Worksheet ss:Name="Metas"><Table>{''.join(filas_metas)}</Table></Worksheet>
 <Worksheet ss:Name="Bitacora"><Table>{''.join(filas_bitacora)}</Table></Worksheet>
 <Worksheet ss:Name="Resumen"><Table>{''.join(filas_resumen)}</Table></Worksheet>
 <Worksheet ss:Name="Creditos"><Table>{''.join(filas_creditos)}</Table></Worksheet>
 <Worksheet ss:Name="Historial"><Table>{''.join(filas_historial)}</Table></Worksheet>
</Workbook>"""

    fecha_str = datetime.now().strftime("%Y%m%d")
    return Response(
        xml,
        mimetype="application/vnd.ms-excel",
        headers={"Content-Disposition": f"attachment; filename=MONETUM_Reporte_{fecha_str}.xls"},
    )


@app.route("/api/actualizar-presupuesto", methods=["POST"])
@csrf.exempt
def actualizar_presupuesto():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    categoria = (datos.get("categoria") or "").strip()
    if not categoria:
        return jsonify({"error": "Categoría requerida"}), 400

    dia_num = parse_int(datos.get("dia_pago"))
    dia_pago = dia_num if dia_num and 1 <= dia_num <= 31 else None

    p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=categoria).first()
    if p:
        p.limite_sugerido = parse_float(datos.get("limite"), 0.0)
        p.gasto_actual = parse_float(datos.get("gasto_actual"), 0.0)
        p.meta_asignada = datos.get("meta", p.meta_asignada)
        if "tipo_gasto" in datos:
            p.tipo_gasto = datos["tipo_gasto"]
        if "dia_pago" in datos:
            p.dia_pago = dia_pago
        if "pagado_mes" in datos:
            p.pagado_mes = bool(datos["pagado_mes"])
    else:
        db.session.add(
            Presupuesto(
                usuario_id=usuario.id,
                categoria=categoria,
                limite_sugerido=parse_float(datos.get("limite"), 0.0),
                gasto_actual=parse_float(datos.get("gasto_actual"), 0.0),
                meta_asignada=datos.get("meta", "🔘"),
                tipo_gasto=datos.get("tipo_gasto", "Fijo"),
                dia_pago=dia_pago,
                pagado_mes=bool(datos.get("pagado_mes", False)),
            )
        )
    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/eliminar-presupuesto", methods=["POST"])
@csrf.exempt
def eliminar_presupuesto():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=(datos.get("categoria") or "").strip()).first()
    if p:
        db.session.delete(p)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/actualizar-deuda", methods=["POST"])
@csrf.exempt
def actualizar_deuda():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    nombre = (datos.get("nombre") or "").strip()
    if not nombre:
        return jsonify({"error": "Nombre requerido"}), 400

    deuda_id = parse_int(datos.get("id"))
    banco = (datos.get("banco") or "Personalizado").strip() or "Personalizado"
    monto = parse_float(datos.get("monto"), 0.0)
    abono_inicial = parse_float(datos.get("abonado"), 0.0)
    interes = parse_float(datos.get("interes"), 0.0)
    cuota = parse_float(datos.get("cuota"), 0.0)
    dia_num = parse_int(datos.get("dia_pago"))
    dia_pago = dia_num if dia_num and 1 <= dia_num <= 31 else None

    d = Deuda.query.filter_by(usuario_id=usuario.id, id=deuda_id).first() if deuda_id else None
    if not d:
        d = Deuda.query.filter_by(usuario_id=usuario.id, nombre_deuda=nombre).first()

    if d:
        d.nombre_deuda = nombre
        d.banco = banco
        d.monto_total = monto
        d.abono_acumulado = abono_inicial
        d.tasa_interes = interes
        d.cuota_mensual = cuota
        d.dia_pago = dia_pago
    else:
        db.session.add(
            Deuda(
                usuario_id=usuario.id,
                nombre_deuda=nombre,
                banco=banco,
                monto_total=monto,
                abono_acumulado=abono_inicial,
                tasa_interes=interes,
                cuota_mensual=cuota,
                dia_pago=dia_pago,
            )
        )
    db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/abonar-deuda", methods=["POST"])
@csrf.exempt
def abonar_deuda():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    did = parse_int(datos.get("id"))
    d = Deuda.query.filter_by(usuario_id=usuario.id, id=did).first() if did else None
    monto = parse_float(datos.get("monto"), 0.0)
    if d and monto > 0:
        d.abono_acumulado = min(d.monto_total, (d.abono_acumulado or 0.0) + monto)
        db.session.commit()
        return jsonify({"status": "ok", "nuevo_abono": d.abono_acumulado})
    return jsonify({"status": "error"}), 400


@app.route("/api/eliminar-deuda", methods=["POST"])
@csrf.exempt
def eliminar_deuda():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    did = parse_int(datos.get("id"))
    d = Deuda.query.filter_by(usuario_id=usuario.id, id=did).first() if did else None
    if d:
        db.session.delete(d)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/agregar-ingreso-extra", methods=["POST"])
@csrf.exempt
def agregar_ingreso_extra():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    concepto = (datos.get("concepto") or "").strip()
    monto = parse_float(datos.get("monto"), 0.0)
    cuenta_id = parse_int(datos.get("cuenta_id"))

    if concepto and monto > 0:
        if cuenta_id:
            c = Cuenta.query.filter_by(usuario_id=usuario.id, id=cuenta_id).first()
            if c:
                c.saldo = (c.saldo or 0.0) + monto
            else:
                cuenta_id = None
        db.session.add(IngresoExtra(usuario_id=usuario.id, concepto=concepto, monto=monto, cuenta_id=cuenta_id))
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/editar-ingreso-extra", methods=["POST"])
@csrf.exempt
def editar_ingreso_extra():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    eid = parse_int(datos.get("id"))
    ie = IngresoExtra.query.filter_by(usuario_id=usuario.id, id=eid).first() if eid else None
    if ie:
        concepto = (datos.get("concepto") or "").strip()
        monto = parse_float(datos.get("monto"), 0.0)
        if concepto and monto > 0:
            if ie.cuenta_id:
                c = Cuenta.query.filter_by(usuario_id=usuario.id, id=ie.cuenta_id).first()
                if c:
                    c.saldo = (c.saldo or 0.0) + (monto - (ie.monto or 0.0))
            ie.concepto = concepto
            ie.monto = monto
            db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/eliminar-ingreso-extra", methods=["POST"])
@csrf.exempt
def eliminar_ingreso_extra():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    eid = parse_int(datos.get("id"))
    ie = IngresoExtra.query.filter_by(usuario_id=usuario.id, id=eid).first() if eid else None
    if ie:
        if ie.cuenta_id:
            c = Cuenta.query.filter_by(usuario_id=usuario.id, id=ie.cuenta_id).first()
            if c:
                c.saldo = (c.saldo or 0.0) - (ie.monto or 0.0)
        db.session.delete(ie)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/crear-mini-reto", methods=["POST"])
@csrf.exempt
def crear_mini_reto():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    titulo = (datos.get("titulo") or "").strip()
    meta_monto = parse_float(datos.get("meta_monto"), 0.0)
    if titulo and meta_monto > 0:
        db.session.add(MiniReto(usuario_id=usuario.id, titulo=titulo, meta_monto=meta_monto))
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/editar-mini-reto", methods=["POST"])
@csrf.exempt
def editar_mini_reto():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    rid = parse_int(datos.get("id"))
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=rid).first() if rid else None
    if reto:
        titulo = (datos.get("titulo") or "").strip()
        meta_monto = parse_float(datos.get("meta_monto"), 0.0)
        ahorrado = parse_float(datos.get("ahorrado_monto"), reto.ahorrado_monto)
        if titulo and meta_monto > 0:
            reto.titulo = titulo
            reto.meta_monto = meta_monto
            reto.ahorrado_monto = max(0.0, ahorrado)
            reto.completado = reto.ahorrado_monto >= reto.meta_monto
            db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/abonar-mini-reto", methods=["POST"])
@csrf.exempt
def abonar_mini_reto():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    rid = parse_int(datos.get("id"))
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=rid).first() if rid else None
    monto = parse_float(datos.get("monto"), 0.0)
    if reto and monto > 0:
        reto.ahorrado_monto = (reto.ahorrado_monto or 0.0) + monto
        if reto.ahorrado_monto >= reto.meta_monto:
            reto.completado = True
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/eliminar-mini-reto", methods=["POST"])
@csrf.exempt
def eliminar_mini_reto():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    rid = parse_int(datos.get("id"))
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=rid).first() if rid else None
    if reto:
        db.session.delete(reto)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/depositar-meta", methods=["POST"])
@csrf.exempt
def depositar_meta():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    if "monto" in datos:
        usuario.ahorro_acumulado = max(0.0, (usuario.ahorro_acumulado or 0.0) + parse_float(datos["monto"], 0.0))
        db.session.commit()
    return jsonify({"status": "ok", "nuevo_acumulado": usuario.ahorro_acumulado})


@app.route("/api/actualizar-inicio", methods=["POST"])
@csrf.exempt
def actualizar_inicio():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    if "salario" in datos:
        usuario.salario_mensual = parse_float(datos["salario"], 0.0)
    if "meta_icono" in datos:
        usuario.meta_global_icono = datos["meta_icono"]
    if "meta_nombre" in datos:
        usuario.meta_global_nombre = datos["meta_nombre"]
    if "meta_objetivo" in datos:
        usuario.meta_global_objetivo = parse_float(datos["meta_objetivo"], 0.0)
    if "meta_aporte" in datos:
        usuario.meta_aporte_mensual = parse_float(datos["meta_aporte"], 0.0)
    if "ahorro_acumulado" in datos:
        usuario.ahorro_acumulado = max(0.0, parse_float(datos["ahorro_acumulado"], 0.0))
    if "moneda" in datos:
        usuario.moneda_activa = datos["moneda"]
    if "idioma" in datos:
        usuario.idioma = datos["idioma"]
    if "modo_oscuro" in datos:
        usuario.modo_oscuro = bool(datos["modo_oscuro"])
    if "fecha_limite_mes" in datos:
        usuario.fecha_limite_mes = datos["fecha_limite_mes"] or None
    db.session.commit()
    return jsonify({"status": "ok", "ahorro_acumulado": usuario.ahorro_acumulado})


@app.route("/api/actualizar-perfil", methods=["POST"])
@csrf.exempt
def actualizar_perfil():
    usuario = obtener_usuario_actual()
    if not usuario:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    cambio_credenciales = False
    nuevo_u = (datos.get("nuevo_username") or "").strip()
    if nuevo_u and nuevo_u != usuario.username:
        if usuario.username == "demonik":
            return jsonify({"error": "El usuario principal demonik no puede cambiar su nombre"}), 400
        if Usuario.query.filter_by(username=nuevo_u).first():
            return jsonify({"error": "Ese nombre de usuario ya existe"}), 400
        usuario.username = nuevo_u
        cambio_credenciales = True
    if datos.get("nuevo_password"):
        usuario.password = generate_password_hash(datos["nuevo_password"].strip())
        cambio_credenciales = True
    db.session.commit()
    if cambio_credenciales:
        session.pop("usuario", None)
        return jsonify({"status": "ok", "redirect": url_for("login")})
    return jsonify({"status": "ok"})


def inicializar_bd():
    with app.app_context():
        db.create_all()
        inspector = inspect(db.engine)
        es_postgres = db.engine.dialect.name == "postgresql"
        bool_true = "TRUE" if es_postgres else "1"
        bool_false = "FALSE" if es_postgres else "0"

        columnas_u = [col["name"] for col in inspector.get_columns("usuarios")]
        columnas_p = [col["name"] for col in inspector.get_columns("presupuestos")]
        columnas_d = [col["name"] for col in inspector.get_columns("deudas")]
        columnas_ie = [col["name"] for col in inspector.get_columns("ingresos_extras")]
        columnas_gd = [col["name"] for col in inspector.get_columns("gastos_diarios")]

        with db.engine.begin() as conn:
            if "es_admin" not in columnas_u:
                conn.execute(text(f"ALTER TABLE usuarios ADD COLUMN es_admin BOOLEAN DEFAULT {bool_false}"))
            if "activo" not in columnas_u:
                conn.execute(text(f"ALTER TABLE usuarios ADD COLUMN activo BOOLEAN DEFAULT {bool_true}"))
            if "moneda_activa" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN moneda_activa VARCHAR(5) DEFAULT 'COP'"))
            if "idioma" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN idioma VARCHAR(5) DEFAULT 'es'"))
            if "modo_oscuro" not in columnas_u:
                conn.execute(text(f"ALTER TABLE usuarios ADD COLUMN modo_oscuro BOOLEAN DEFAULT {bool_true}"))
            if "meta_aporte_mensual" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN meta_aporte_mensual FLOAT DEFAULT 0.0"))
            if "ahorro_acumulado" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN ahorro_acumulado FLOAT DEFAULT 0.0"))
            if "fecha_limite_mes" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN fecha_limite_mes VARCHAR(10)"))
            if "tema_color_1" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN tema_color_1 VARCHAR(20) DEFAULT '#8a7cfb'"))
            if "tema_color_2" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN tema_color_2 VARCHAR(20) DEFAULT '#6c5ce7'"))
            if "tema_combinar" not in columnas_u:
                conn.execute(text(f"ALTER TABLE usuarios ADD COLUMN tema_combinar BOOLEAN DEFAULT {bool_false}"))
            if "tema_fondo" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN tema_fondo VARCHAR(20) DEFAULT '#0b0f19'"))
            if "login_fondo" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN login_fondo VARCHAR(30) DEFAULT '#0b0f19'"))
            if "ultimo_acceso" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN ultimo_acceso VARCHAR(30)"))
            if "total_ingresos_sesion" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN total_ingresos_sesion INTEGER DEFAULT 0"))
            if "tipo_gasto" not in columnas_p:
                conn.execute(text("ALTER TABLE presupuestos ADD COLUMN tipo_gasto VARCHAR(20) DEFAULT 'Fijo'"))
            if "dia_pago" not in columnas_p:
                conn.execute(text("ALTER TABLE presupuestos ADD COLUMN dia_pago INTEGER"))
            if "pagado_mes" not in columnas_p:
                conn.execute(text(f"ALTER TABLE presupuestos ADD COLUMN pagado_mes BOOLEAN DEFAULT {bool_false}"))
            if "banco" not in columnas_d:
                conn.execute(text("ALTER TABLE deudas ADD COLUMN banco VARCHAR(60) DEFAULT 'Personalizado'"))
            if "abono_acumulado" not in columnas_d:
                conn.execute(text("ALTER TABLE deudas ADD COLUMN abono_acumulado FLOAT DEFAULT 0.0"))
            if "dia_pago" not in columnas_d:
                conn.execute(text("ALTER TABLE deudas ADD COLUMN dia_pago INTEGER"))
            if "pagado_mes" not in columnas_d:
                conn.execute(text(f"ALTER TABLE deudas ADD COLUMN pagado_mes BOOLEAN DEFAULT {bool_false}"))
            if "cuenta_id" not in columnas_ie:
                conn.execute(text("ALTER TABLE ingresos_extras ADD COLUMN cuenta_id INTEGER"))
            if "cuenta_id" not in columnas_gd:
                conn.execute(text("ALTER TABLE gastos_diarios ADD COLUMN cuenta_id INTEGER"))

        mi_usuario_fijo = "demonik"
        mi_clave_fija = "demonik22*"
        admin = Usuario.query.filter_by(username=mi_usuario_fijo).first()
        if not admin:
            db.session.add(
                Usuario(
                    username=mi_usuario_fijo,
                    password=generate_password_hash(mi_clave_fija),
                    es_admin=True,
                    activo=True,
                    salario_mensual=2500000.0,
                )
            )
            db.session.commit()
        else:
            cambio = False
            if not admin.password.startswith(("scrypt:", "pbkdf2:")):
                admin.password = generate_password_hash(mi_clave_fija)
                cambio = True
            if not admin.es_admin:
                admin.es_admin = True
                cambio = True
            if admin.activo is False:
                admin.activo = True
                cambio = True
            if cambio:
                db.session.commit()


inicializar_bd()

if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=puerto, debug=False)
