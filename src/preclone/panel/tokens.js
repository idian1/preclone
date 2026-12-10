const campo = (id) => document.getElementById(id);
const acceso = campo("acceso");
const panel = campo("panel");
const lista = campo("lista");
const salida = campo("token");
const salidaAprobacion = campo("clave-aprobacion");
const aviso = campo("mensaje");
const fechas = new Intl.DateTimeFormat("es-CL", { dateStyle: "short", timeStyle: "short" });
let clave = "";
let registros = [];
let tokenMostrado;
let trabajando = false;

function informar(mensaje, error = false) {
  aviso.textContent = mensaje;
  aviso.classList.toggle("error", error);
}

function ocultarToken() {
  salida.value = "";
  salidaAprobacion.value = "";
  campo("nuevo").hidden = true;
  campo("opciones-rest").open = false;
  tokenMostrado = undefined;
}

function cerrarSesion() {
  clave = "";
  registros = [];
  lista.replaceChildren();
  ocultarToken();
  panel.hidden = true;
  acceso.hidden = false;
  campo("clave").focus();
}

async function solicitar(ruta = "", opciones = {}) {
  const respuesta = await fetch(`/admin/tokens${ruta}`, {
    ...opciones,
    headers: { Authorization: `Bearer ${clave}`, ...opciones.headers },
  });
  if (respuesta.status === 401) cerrarSesion();
  if (!respuesta.ok) {
    const datos = await respuesta.json().catch(() => ({}));
    const detalle = typeof datos.detail === "string" ? datos.detail : "Intenta de nuevo.";
    throw new Error(detalle);
  }
  if (respuesta.status !== 204) return respuesta.json();
}

function renderizarTokens() {
  lista.replaceChildren();
  if (!registros.length) {
    const celda = lista.insertRow().insertCell();
    celda.colSpan = 4;
    celda.textContent = "Aún no hay tokens emitidos.";
  }

  for (const registro of registros) {
    const fila = lista.insertRow();
    const vencimiento = new Date(registro.vence_en);
    const estado = registro.revocado_en ? "Revocado" : vencimiento <= new Date() ? "Vencido" : "Activo";
    fila.insertCell().textContent = registro.nombre;
    fila.insertCell().textContent = fechas.format(vencimiento);
    fila.insertCell().textContent = estado;
    const accion = fila.insertCell();
    if (estado === "Activo") {
      const boton = document.createElement("button");
      boton.type = "button";
      boton.className = "secundario";
      boton.textContent = "Revocar";
      boton.setAttribute("aria-label", `Revocar token de ${registro.nombre}`);
      boton.addEventListener("click", () => ejecutar(boton, async () => {
        await solicitar(`/${registro.id}`, { method: "DELETE" });
        registro.revocado_en = new Date().toISOString();
        if (registro.id === tokenMostrado) ocultarToken();
        renderizarTokens();
        informar("Token revocado.");
      }));
      accion.append(boton);
    }
  }
}

async function ejecutar(boton, operacion) {
  if (trabajando) return;
  trabajando = true;
  boton.disabled = true;
  campo("salir").disabled = true;
  try {
    await operacion();
  } catch (error) {
    informar(error.message, true);
  } finally {
    trabajando = false;
    boton.disabled = false;
    campo("salir").disabled = false;
  }
}

acceso.addEventListener("submit", (evento) => {
  evento.preventDefault();
  ejecutar(campo("entrar"), async () => {
    clave = campo("clave").value.trim();
    campo("clave").value = "";
    registros = await solicitar();
    renderizarTokens();
    acceso.hidden = true;
    panel.hidden = false;
    campo("nombre").focus();
    informar("Sesión iniciada.");
  });
});

campo("crear").addEventListener("submit", (evento) => {
  evento.preventDefault();
  ejecutar(campo("generar"), async () => {
    const nombre = campo("nombre").value.trim();
    const minutos = campo("minutos").valueAsNumber;
    const { token, clave_aprobacion: claveAprobacion, ...registro } = await solicitar("", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nombre, minutos }),
    });
    registros.unshift(registro);
    tokenMostrado = registro.id;
    salida.value = token;
    salidaAprobacion.value = claveAprobacion;
    campo("nuevo").hidden = false;
    campo("nombre").value = "";
    renderizarTokens();
    informar("Token creado.");
  });
});

async function copiar(entrada, mensaje, prefijo = "") {
  try {
    await navigator.clipboard.writeText(prefijo + entrada.value);
    informar(mensaje);
  } catch {
    entrada.select();
    informar(prefijo ? "Copia el token seleccionado y añade Bearer delante en el campo Valor."
                    : "Seleccioné el valor para que lo copies.");
  }
}

campo("copiar").addEventListener("click", () => copiar(salida, "Token copiado."));
campo("copiar-codex").addEventListener("click", () => copiar(salida, "Valor de Authorization copiado.", "Bearer "));
campo("copiar-aprobacion").addEventListener("click", () => copiar(salidaAprobacion, "Clave copiada."));

campo("salir").addEventListener("click", () => {
  cerrarSesion();
  informar("Sesión cerrada.");
});
