import os
from datetime import timedelta
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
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


class Presupuesto(db.Model):
    __tablename__ = "presupuestos"
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    categoria = db.Column(db.String(50), nullable=False)
    limite_sugerido = db.Column(db.Float, nullable=False)
    gasto_actual = db.Column(db.Float, default=0.0)
    meta_asignada = db.Column(db.String(50), nullable=True)
    tipo_gasto = db.Column(db.String(20), default="Fijo")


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

    presupuestos = Presupuesto.query.filter_by(usuario_id=usuario.id).all()
    deudas = Deuda.query.filter_by(usuario_id=usuario.id).all()
    ingresos_extras = IngresoExtra.query.filter_by(usuario_id=usuario.id).all()
    mini_retos = MiniReto.query.filter_by(usuario_id=usuario.id).all()
    return render_template(
        "index.html",
        usuario=usuario,
        presupuestos=presupuestos,
        deudas=deudas,
        ingresos_extras=ingresos_extras,
        mini_retos=mini_retos,
    )


@app.route("/api/actualizar-presupuesto", methods=["POST"])
@csrf.exempt
def actualizar_presupuesto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    p = Presupuesto.query.filter_by(usuario_id=usuario.id, categoria=datos["categoria"]).first()
    if p:
        p.limite_sugerido = float(datos["limite"])
        p.gasto_actual = float(datos["gasto_actual"])
        p.meta_asignada = datos["meta"]
        if "tipo_gasto" in datos:
            p.tipo_gasto = datos["tipo_gasto"]
    else:
        db.session.add(
            Presupuesto(
                usuario_id=usuario.id,
                categoria=datos["categoria"],
                limite_sugerido=float(datos["limite"]),
                gasto_actual=float(datos["gasto_actual"]),
                meta_asignada=datos["meta"],
                tipo_gasto=datos.get("tipo_gasto", "Fijo"),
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

    banco = datos.get("banco", "Personalizado").strip() or "Personalizado"
    monto = float(datos.get("monto", 0))
    abono_inicial = float(datos.get("abonado", 0))
    interes = float(datos.get("interes", 0))
    cuota = float(datos.get("cuota", 0))

    d = Deuda.query.filter_by(usuario_id=usuario.id, nombre_deuda=nombre).first()
    if d:
        d.banco = banco
        d.monto_total = monto
        d.abono_acumulado = abono_inicial
        d.tasa_interes = interes
        d.cuota_mensual = cuota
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
    if "id" in datos:
        d = Deuda.query.filter_by(usuario_id=usuario.id, id=datos["id"]).first()
    else:
        d = Deuda.query.filter_by(usuario_id=usuario.id, nombre_deuda=datos.get("nombre")).first()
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
    if concepto and monto > 0:
        db.session.add(IngresoExtra(usuario_id=usuario.id, concepto=concepto, monto=monto))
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


@app.route("/api/abonar-mini-reto", methods=["POST"])
@csrf.exempt
def abonar_mini_reto():
    if "usuario" not in session:
        return jsonify({"error": "No autorizado"}), 403
    datos = request.get_json(silent=True) or {}
    usuario = Usuario.query.filter_by(username=session["usuario"]).first()
    reto_id = datos.get("id")
    monto = float(datos.get("monto", 0))
    reto = MiniReto.query.filter_by(usuario_id=usuario.id, id=reto_id).first()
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
    if "moneda" in datos:
        usuario.moneda_activa = datos["moneda"]
    if "idioma" in datos:
        usuario.idioma = datos["idioma"]
    if "modo_oscuro" in datos:
        usuario.modo_oscuro = bool(datos["modo_oscuro"])
    db.session.commit()
    return jsonify({"status": "ok"})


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
        bool_default = "TRUE" if es_postgres else "1"

        columnas_u = [col["name"] for col in inspector.get_columns("usuarios")]
        columnas_p = [col["name"] for col in inspector.get_columns("presupuestos")]
        columnas_d = [col["name"] for col in inspector.get_columns("deudas")]

        with db.engine.begin() as conn:
            if "moneda_activa" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN moneda_activa VARCHAR(5) DEFAULT 'COP'"))
            if "idioma" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN idioma VARCHAR(5) DEFAULT 'es'"))
            if "modo_oscuro" not in columnas_u:
                conn.execute(text(f"ALTER TABLE usuarios ADD COLUMN modo_oscuro BOOLEAN DEFAULT {bool_default}"))
            if "meta_aporte_mensual" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN meta_aporte_mensual FLOAT DEFAULT 0.0"))
            if "ahorro_acumulado" not in columnas_u:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN ahorro_acumulado FLOAT DEFAULT 0.0"))
            if "tipo_gasto" not in columnas_p:
                conn.execute(text("ALTER TABLE presupuestos ADD COLUMN tipo_gasto VARCHAR(20) DEFAULT 'Fijo'"))
            if "banco" not in columnas_d:
                conn.execute(text("ALTER TABLE deudas ADD COLUMN banco VARCHAR(60) DEFAULT 'Personalizado'"))
            if "abono_acumulado" not in columnas_d:
                conn.execute(text("ALTER TABLE deudas ADD COLUMN abono_acumulado FLOAT DEFAULT 0.0"))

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
