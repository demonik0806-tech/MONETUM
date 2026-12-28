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
    moneda_activa = db.Column(db.String(5), default="COP")
    idioma = db.Column(db.String(5), default="es")
    modo_oscuro = db.Column(db.Boolean, default=True)
    fecha_limite_mes = db.Column(db.String(10), nullable=True)


class Cuenta(db.Model):
    __tablename__ = "cuentas"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    nombre = db.Column(db.String(60), nullable=False)
    tipo = db.Column(db.String(30), default="Banco")
    saldo = db.Column(db.Float, default=0.0)
    icono = db.Column(db.String(10), default="🏦")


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
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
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

    cuentas = Cuenta.query.filter_by(usuario_id=usuario.id).order_by(Cuenta.id.asc()).all()
    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()
    mini_retos = MiniReto.query.filter_by(usuario_id=usuario.id).all()
    historial = HistorialMensual.query.filter_by(usuario_id=usuario.id).order_by(HistorialMensual.id.desc()).all()
    gastos_diarios = GastoDiario.query.filter_by(usuario_id=usuario.id).order_by(GastoDiario.id.desc()).limit(50).all()
    cuentas_map = {c.id: c.nombre for c in cuentas}
    return render_template(
        "index.html",
        usuario=usuario,
        cuentas=cuentas,
        cuentas_map=cuentas_map,
        presupuestos=presupuestos,
        deudas=deudas,
        ingresos_extras=ingresos_extras,
        mini_retos=mini_retos,
        historial=historial,
        gastos_diarios=gastos_diarios,
    )


# ====== CUENTAS Y BILLETERAS ======
@app.route("/api/guardar-cuenta", methods=["POST"])
@csrf.exempt
def guardar_cuenta():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    nombre = (datos.get("nombre") or "").strip()
    tipo = (datos.get("tipo") or "Banco").strip()
    icono = (datos.get("icono") or "🏦").strip()
    saldo = float(datos.get("saldo", 0))
    cuenta_id = datos.get("id")

    if not nombre:
        return jsonify({"error": "Nombre requerido"}), 400

    c = Cuenta.query.filter_by(usuario_id=usuario.id, id=int(cuenta_id)).first() if cuenta_id else None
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    c = Cuenta.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    if c:
        db.session.delete(c)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/transferir-cuenta", methods=["POST"])
@csrf.exempt
def transferir_cuenta():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    origen_id = datos.get("origen_id")
    destino_id = datos.get("destino_id")
    monto = float(datos.get("monto", 0))

    if not origen_id or not destino_id or str(origen_id) == str(destino_id) or monto <= 0:
        return jsonify({"error": "Selecciona dos cuentas distintas y un monto válido"}), 400

    origen = Cuenta.query.filter_by(usuario_id=usuario.id, id=int(origen_id)).first()
    destino = Cuenta.query.filter_by(usuario_id=usuario.id, id=int(destino_id)).first()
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    deuda_id = datos.get("id")
    pagado = bool(datos.get("pagado", False))
    d = Deuda.query.filter_by(usuario_id=usuario.id, id=deuda_id).first()
    if d:
        d.pagado_mes = pagado
        db.session.commit()
    return jsonify({"status": "ok", "pagado": pagado})


# ====== GASTOS RÁPIDOS (CON DESCUENTO AUTOMÁTICO DE CUENTA) ======
@app.route("/api/registrar-gasto-rapido", methods=["POST"])
@csrf.exempt
def registrar_gasto_rapido():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()

    categoria = (datos.get("categoria") or "").strip()
    descripcion = (datos.get("descripcion") or "").strip()
    monto = float(datos.get("monto", 0))
    fecha = (datos.get("fecha") or datetime.now().strftime("%Y-%m-%d")).strip()
    cuenta_raw = datos.get("cuenta_id")
    cuenta_id = int(cuenta_raw) if str(cuenta_raw or "").strip().isdigit() else None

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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    gd = GastoDiario.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()

    periodo = (datos.get("periodo") or datetime.now().strftime("%Y-%m")).strip()
    fecha_cierre = (datos.get("fecha_cierre") or datetime.now().strftime("%Y-%m-%d")).strip()
    reiniciar_gastos = bool(datos.get("reiniciar_gastos", True))

    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()

    total_extras = sum(ie.monto or 0.0 for ie in ingresos_extras)
    ingresos_totales = (usuario.salario_mensual or 0.0) + total_extras
    total_presupuesto = sum(max(p.limite_sugerido or 0.0, p.gasto_actual or 0.0) for p in presupuestos)
    total_gastado = sum(p.gasto_actual or 0.0 for p in presupuestos)
    total_deudas = sum(
        (d.cuota_mensual or 0.0) for d in deudas if ((d.monto_total or 0.0) - (d.abono_acumulado or 0.0)) > 0
    )
    aporte_meta = usuario.meta_aporte_mensual or 0.0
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    h = HistorialMensual.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    if h:
        db.session.delete(h)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/exportar-excel")
def exportar_excel():
    if "usuario" not in session:
        return redirect(url_for("login"))
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    if not usuario:
        return redirect(url_for("login"))

    cuentas = Cuenta.query.filter_by(usuario_id=usuario.id).all()
    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()
    mini_retos = MiniReto.query.filter_by(usuario_id=usuario.id).all()
    historial = HistorialMensual.query.filter_by(usuario_id=usuario.id).order_by(HistorialMensual.id.desc()).all()
    gastos_diarios = GastoDiario.query.filter_by(usuario_id=usuario.id).order_by(GastoDiario.id.desc()).all()

    total_extras = sum(ie.monto for ie in ingresos_extras)
    ingresos_totales = (usuario.salario_mensual or 0.0) + total_extras
    total_cartera = sum(max(p.limite_sugerido or 0.0, p.gasto_actual or 0.0) for p in presupuestos)
    total_gastado = sum(p.gasto_actual or 0.0 for p in presupuestos)
    total_cuotas = sum(
        (d.cuota_mensual or 0.0) for d in deudas if (d.monto_total - (d.abono_acumulado or 0.0)) > 0
    )
    aporte_meta = usuario.meta_aporte_mensual or 0.0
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
        + celda_txt("Brecha vs 100%", "Header")
        + "</Row>"
    ]
    for p in presupuestos:
        lim = p.limite_sugerido or 0.0
        gas = p.gasto_actual or 0.0
        pct = (gas / lim * 100.0) if lim > 0 else (100.0 if gas > 0 else 0.0)
        brecha = 100.0 - pct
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
            + celda_txt(f"{brecha:+.1f}%", st)
            + "</Row>"
        )

    filas_cuentas = [
        "<Row>" + celda_txt("Cuenta", "Header") + celda_txt("Tipo", "Header") + celda_txt("Saldo", "Header") + "</Row>"
    ]
    for c in cuentas:
        filas_cuentas.append(
            "<Row>" + celda_txt(c.nombre) + celda_txt(c.tipo) + celda_num(c.saldo, "Verde" if (c.saldo or 0) >= 0 else "Rojo") + "</Row>"
        )

    filas_resumen = [
        "<Row>" + celda_txt("Concepto", "Header") + celda_txt("Valor", "Header") + "</Row>",
        "<Row>" + celda_txt("Fecha Límite del Mes") + celda_txt(usuario.fecha_limite_mes or "No definida") + "</Row>",
        "<Row>" + celda_txt("Salario Base") + celda_num(usuario.salario_mensual) + "</Row>",
        "<Row>" + celda_txt("Ingresos Extras") + celda_num(total_extras) + "</Row>",
        "<Row>" + celda_txt("Total Ingresos", "Header") + celda_num(ingresos_totales, "Header") + "</Row>",
        "<Row>" + celda_txt("Presupuesto Cartera") + celda_num(total_cartera) + "</Row>",
        "<Row>" + celda_txt("Gasto Real Ejecutado") + celda_num(total_gastado) + "</Row>",
        "<Row>" + celda_txt("Cuotas de Créditos Activos") + celda_num(total_cuotas) + "</Row>",
        "<Row>" + celda_txt("Aporte Mensual a Meta") + celda_num(aporte_meta) + "</Row>",
        "<Row>" + celda_txt("Saldo Libre Mensual", "Verde" if saldo_libre >= 0 else "Rojo") + celda_num(saldo_libre, "Verde" if saldo_libre >= 0 else "Rojo") + "</Row>",
    ]

    filas_creditos = [
        "<Row>"
        + celda_txt("Crédito", "Header")
        + celda_txt("Banco", "Header")
        + celda_txt("Valor Total", "Header")
        + celda_txt("Abonado", "Header")
        + celda_txt("Saldo Pendiente", "Header")
        + celda_txt("Interés % M.V.", "Header")
        + celda_txt("Cuota Mensual", "Header")
        + celda_txt("Pagado Mes", "Header")
        + "</Row>"
    ]
    for d in deudas:
        ab = d.abono_acumulado or 0.0
        rest = max(0.0, (d.monto_total or 0.0) - ab)
        filas_creditos.append(
            "<Row>"
            + celda_txt(d.nombre_deuda)
            + celda_txt(d.banco or "Personalizado")
            + celda_num(d.monto_total)
            + celda_num(ab)
            + celda_num(rest)
            + celda_num(d.tasa_interes)
            + celda_num(d.cuota_mensual)
            + celda_txt("SÍ" if d.pagado_mes else "NO", "Verde" if d.pagado_mes else "Amarillo")
            + "</Row>"
        )

    meta_obj = usuario.meta_global_objetivo or 0.0
    meta_aho = usuario.ahorro_acumulado or 0.0
    meta_pct = (meta_aho / meta_obj * 100.0) if meta_obj > 0 else 0.0
    filas_metas = [
        "<Row>" + celda_txt("Meta / Reto", "Header") + celda_txt("Objetivo", "Header") + celda_txt("Ahorrado", "Header") + celda_txt("% Avance", "Header") + "</Row>",
        "<Row>" + celda_txt(f"PRINCIPAL: {usuario.meta_global_nombre or 'Mi Proyecto'}") + celda_num(meta_obj) + celda_num(meta_aho) + celda_txt(f"{meta_pct:.1f}%") + "</Row>",
    ]
    for mr in mini_retos:
        pct_r = (mr.ahorrado_monto / mr.meta_monto * 100.0) if mr.meta_monto > 0 else 0.0
        filas_metas.append("<Row>" + celda_txt(mr.titulo) + celda_num(mr.meta_monto) + celda_num(mr.ahorrado_monto) + celda_txt(f"{pct_r:.1f}%") + "</Row>")

    filas_historial = [
        "<Row>" + celda_txt("Periodo", "Header") + celda_txt("Fecha", "Header") + celda_txt("Ingresos", "Header") + celda_txt("Gastado", "Header") + celda_txt("Saldo Libre", "Header") + "</Row>"
    ]
    for h in historial:
        filas_historial.append("<Row>" + celda_txt(h.periodo) + celda_txt(h.fecha_cierre) + celda_num(h.ingresos_totales) + celda_num(h.total_gastado) + celda_num(h.saldo_libre) + "</Row>")

    filas_bitacora = [
        "<Row>" + celda_txt("Fecha", "Header") + celda_txt("Categoría", "Header") + celda_txt("Descripción", "Header") + celda_txt("Monto", "Header") + "</Row>"
    ]
    for gd in gastos_diarios:
        filas_bitacora.append("<Row>" + celda_txt(gd.fecha) + celda_txt(gd.categoria) + celda_txt(gd.descripcion) + celda_num(gd.monto) + "</Row>")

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
 <Worksheet ss:Name="Bitacora"><Table>{''.join(filas_bitacora)}</Table></Worksheet>
 <Worksheet ss:Name="Resumen"><Table>{''.join(filas_resumen)}</Table></Worksheet>
 <Worksheet ss:Name="Creditos"><Table>{''.join(filas_creditos)}</Table></Worksheet>
 <Worksheet ss:Name="Metas"><Table>{''.join(filas_metas)}</Table></Worksheet>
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    dia_pago_raw = datos.get("dia_pago")
    dia_pago = int(dia_pago_raw) if str(dia_pago_raw).strip().isdigit() and 1 <= int(dia_pago_raw) <= 31 else None

    p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=datos["categoria"]).first()
    if p:
        p.limite_sugerido = float(datos["limite"])
        p.gasto_actual = float(datos["gasto_actual"])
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
                categoria=datos["categoria"],
                limite_sugerido=float(datos["limite"]),
                gasto_actual=float(datos["gasto_actual"]),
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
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
    nombre = datos.get("nombre", "").strip()
    if not nombre:
        return jsonify({"error": "Nombre requerido"}), 400

    deuda_id = datos.get("id")
    banco = datos.get("banco", "Personalizado").strip() or "Personalizado"
    monto = float(datos.get("monto", 0))
    abono_inicial = float(datos.get("abonado", 0))
    interes = float(datos.get("interes", 0))
    cuota = float(datos.get("cuota", 0))
    dia_pago_raw = datos.get("dia_pago")
    dia_pago = int(dia_pago_raw) if str(dia_pago_raw).strip().isdigit() and 1 <= int(dia_pago_raw) <= 31 else None

    d = Deuda.query.filter_by(usuario_id=usuario.id, id=int(deuda_id)).first() if deuda_id else None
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    deuda_id = datos.get("id")
    monto = float(datos.get("monto", 0))
    d = Deuda.query.filter_by(usuario_id=usuario.id, id=deuda_id).first()
    if d and monto > 0:
        d.abono_acumulado = min(d.monto_total, (d.abono_acumulado or 0.0) + monto)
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
    d = (
        Deuda.query.filter_by(usuario_id=usuario.id, id=datos["id"]).first()
        if "id" in datos
        else Deuda.query.filter_by(usuario_id=usuario.id, nombre_deuda=datos.get("nombre")).first()
    )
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
    concepto = datos.get("concepto", "").strip()
    monto = float(datos.get("monto", 0))
    cuenta_raw = datos.get("cuenta_id")
    cuenta_id = int(cuenta_raw) if str(cuenta_raw or "").strip().isdigit() else None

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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    ie = IngresoExtra.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    if ie:
        concepto = datos.get("concepto", "").strip()
        monto = float(datos.get("monto", 0))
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    ie = IngresoExtra.query.filter_by(usuario_id=usuario.id, id=datos["id"]).first()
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    titulo = datos.get("titulo", "").strip()
    meta_monto = float(datos.get("meta_monto", 0))
    if titulo and meta_monto > 0:
        db.session.add(MiniReto(usuario_id=usuario.id, titulo=titulo, meta_monto=meta_monto))
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/editar-mini-reto", methods=["POST"])
@csrf.exempt
def editar_mini_reto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    if reto:
        titulo = datos.get("titulo", "").strip()
        meta_monto = float(datos.get("meta_monto", 0))
        ahorrado = float(datos.get("ahorrado_monto", reto.ahorrado_monto))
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=datos.get("id")).first()
    monto = float(datos.get("monto", 0))
    if reto and monto > 0:
        reto.ahorrado_monto += monto
        if reto.ahorrado_monto >= reto.meta_monto:
            reto.completado = True
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/eliminar-mini-reto", methods=["POST"])
@csrf.exempt
def eliminar_mini_reto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=datos["id"]).first()
    if reto:
        db.session.delete(reto)
        db.session.commit()
    return jsonify({"status": "ok"})


@app.route("/api/depositar-meta", methods=["POST"])
@csrf.exempt
def depositar_meta():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    if "monto" in datos:
        usuario.ahorro_acumulado += float(datos["monto"])
        db.session.commit()
    return jsonify({"status": "ok", "nuevo_acumulado": usuario.ahorro_acumulado})


@app.route("/api/actualizar-inicio", methods=["POST"])
@csrf.exempt
def actualizar_inicio():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    if "salario" in datos:
        usuario.salario_mensual = float(datos["salario"])
    if "meta_icono" in datos:
        usuario.meta_global_icono = datos["meta_icono"]
    if "meta_nombre" in datos:
        usuario.meta_global_nombre = datos["meta_nombre"]
    if "meta_objetivo" in datos:
        usuario.meta_global_objetivo = float(datos["meta_objetivo"])
    if "meta_aporte" in datos:
        usuario.meta_aporte_mensual = float(datos["meta_aporte"])
    if "ahorro_acumulado" in datos:
        usuario.ahorro_acumulado = max(0.0, float(datos["ahorro_acumulado"]))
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
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    cambio_credenciales = False
    if datos.get("nuevo_username") and datos["nuevo_username"] != usuario.username:
        usuario.username = datos["nuevo_username"]
        cambio_credenciales = True
    if datos.get("nuevo_password"):
        usuario.password = generate_password_hash(datos["nuevo_password"])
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
            db.session.add(Usuario(username=mi_usuario_fijo, password=generate_password_hash(mi_clave_fija)))
            db.session.commit()
        elif not admin.password.startswith(("scrypt:", "pbkdf2:")):
            admin.password = generate_password_hash(mi_clave_fija)
            db.session.commit()


inicializar_bd()

if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=puerto, debug=False)
