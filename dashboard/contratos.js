// Página de contratos: lee data/contratos.json (lo genera `datos-mx exportar`)
// y dibuja el resumen, la gráfica mensual y los dos rankings. Si además existe
// data/proveedores.json, agrega lo que el DENUE dice de las empresas
// proveedoras. Sin librerías.
"use strict";

const SVG = "http://www.w3.org/2000/svg";

// La fuente distingue más de 60 procedimientos; el pipeline los reduce a cinco
// y aquí quedan tres, que son los que se distinguen bien en una gráfica.
// El color es fijo por grupo: no cambia al filtrar.
const GRUPOS = [
  { nombre: "Licitación pública", color: "var(--serie-1)", origen: ["Licitación pública"] },
  { nombre: "Adjudicación directa", color: "var(--serie-2)", origen: ["Adjudicación directa"] },
  {
    nombre: "Otros procedimientos",
    color: "var(--serie-3)",
    origen: ["Invitación a tres", "Entre entes públicos", "Otro o sin dato"],
  },
];

const estado = { datos: null, denue: null, anio: "todos" };

// ---------- Formato ----------

const numero = (valor, decimales = 0) =>
  valor.toLocaleString("es-MX", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });

// Pesos en palabras: en español un billón es un millón de millones.
function pesos(valor) {
  const absoluto = Math.abs(valor);
  if (absoluto >= 1e12) return { cifra: numero(valor / 1e12, 2), unidad: "billones de pesos" };
  if (absoluto >= 1e9) return { cifra: numero(valor / 1e9, 1), unidad: "mil millones de pesos" };
  if (absoluto >= 1e6) return { cifra: numero(valor / 1e6, 1), unidad: "millones de pesos" };
  return { cifra: numero(valor), unidad: "pesos" };
}
const pesosTexto = (valor) => {
  const { cifra, unidad } = pesos(valor);
  return `${cifra} ${unidad}`;
};
// Versión corta para ejes y puntas de barra, en miles de millones de pesos.
const mmdp = (valor, decimales = 1) => `${numero(valor / 1e9, decimales)} mmdp`;

const aFecha = (texto) => {
  const [anio, mes, dia] = texto.split("-").map(Number);
  return Date.UTC(anio, mes - 1, dia);
};
const fmtMes = new Intl.DateTimeFormat("es-MX", { month: "long", year: "numeric", timeZone: "UTC" });
const fmtMesCorto = new Intl.DateTimeFormat("es-MX", { month: "short", timeZone: "UTC" });

function crear(etiqueta, atributos = {}, texto) {
  const nodo = document.createElement(etiqueta);
  for (const [nombre, valor] of Object.entries(atributos)) nodo.setAttribute(nombre, valor);
  if (texto !== undefined) nodo.textContent = texto;
  return nodo;
}

function svg(etiqueta, atributos = {}, texto) {
  const nodo = document.createElementNS(SVG, etiqueta);
  for (const [nombre, valor] of Object.entries(atributos)) nodo.setAttribute(nombre, valor);
  if (texto !== undefined) nodo.textContent = texto;
  return nodo;
}

const tooltip = () => document.getElementById("tooltip");

function colocarTooltip(x, y) {
  const caja = tooltip();
  caja.hidden = false;
  const ancho = caja.offsetWidth;
  const izquierda = x + 14 + ancho > window.innerWidth ? x - 14 - ancho : x + 14;
  caja.style.left = `${Math.max(8, izquierda)}px`;
  caja.style.top = `${Math.max(8, y)}px`;
}

// ---------- Tarjetas ----------

function dibujarTarjetas() {
  const contenedor = document.getElementById("tarjetas");
  contenedor.replaceChildren();
  const clave = estado.anio === "todos" ? null : Number(estado.anio);
  const resumen = estado.datos.resumen.find((fila) => fila.anio === clave);
  if (!resumen) return;

  const monto = pesos(resumen.importe_mxn_real);
  const parteMonto = (resumen.importe_adjudicacion_directa / resumen.importe_mxn_real) * 100;
  const parteContratos = (resumen.contratos_adjudicacion_directa / resumen.contratos) * 100;
  const tarjetas = [
    {
      nombre: "Contratos",
      valor: numero(resumen.contratos),
      detalle: `${numero(resumen.instituciones)} instituciones compradoras`,
    },
    {
      nombre: "Monto contratado",
      valor: monto.cifra,
      unidad: monto.unidad,
      detalle: "En pesos constantes",
    },
    {
      nombre: "Adjudicación directa",
      valor: numero(parteMonto, 1),
      unidad: "% del monto",
      detalle: `${numero(parteContratos, 1)}% de los contratos`,
    },
    {
      nombre: "Proveedores",
      valor: numero(resumen.proveedores),
      detalle: `${numero((resumen.contratos_personas_fisicas / resumen.contratos) * 100, 1)}% de los contratos son con personas físicas`,
    },
  ];

  for (const tarjeta of tarjetas) {
    const articulo = crear("article", { class: "tarjeta" });
    articulo.append(crear("p", { class: "tarjeta-nombre" }, tarjeta.nombre));
    const valor = crear("p", { class: "tarjeta-valor" }, tarjeta.valor);
    if (tarjeta.unidad) valor.append(crear("span", { class: "tarjeta-unidad" }, tarjeta.unidad));
    articulo.append(valor, crear("p", { class: "tarjeta-detalle" }, tarjeta.detalle));
    contenedor.append(articulo);
  }
}

// ---------- Estructura común de cada gráfica ----------

function figura(id, titulo) {
  let nodo = document.getElementById(id);
  if (nodo) return nodo;
  nodo = crear("figure", { class: "grafica", id });
  const cabecera = crear("div", { class: "grafica-cabecera" });
  const titulos = crear("figcaption");
  titulos.append(crear("h2", {}, titulo), crear("p", { class: "grafica-subtitulo" }));
  const boton = crear("button", { class: "boton-tabla", type: "button", "aria-expanded": "false" }, "Ver tabla");
  cabecera.append(titulos, boton);
  const tabla = crear("div", { class: "tabla-contenedor", hidden: "" });
  nodo.append(cabecera, crear("div", { class: "cuerpo" }), tabla);
  boton.addEventListener("click", () => {
    tabla.hidden = !tabla.hidden;
    boton.setAttribute("aria-expanded", String(!tabla.hidden));
    boton.textContent = tabla.hidden ? "Ver tabla" : "Ocultar tabla";
  });
  document.getElementById("graficas").append(nodo);
  return nodo;
}

function tabla(nodo, encabezados, filas) {
  const elemento = crear("table");
  const cabecera = crear("tr");
  encabezados.forEach((texto) => cabecera.append(crear("th", { scope: "col" }, texto)));
  elemento.appendChild(crear("thead")).append(cabecera);
  const cuerpo = elemento.appendChild(crear("tbody"));
  for (const celdas of filas) {
    const fila = crear("tr");
    celdas.forEach((texto) => fila.append(crear("td", {}, texto)));
    cuerpo.append(fila);
  }
  nodo.querySelector(".tabla-contenedor").replaceChildren(elemento);
}

// ---------- Gráfica mensual: columnas apiladas ----------

function marcas(maximo, cuantas = 5) {
  const bruto = (maximo || 1) / cuantas;
  const potencia = 10 ** Math.floor(Math.log10(bruto));
  const paso = [1, 2, 5, 10].map((m) => m * potencia).find((p) => p >= bruto);
  const lista = [];
  for (let valor = 0; valor < maximo + paso; valor += paso) lista.push(valor);
  return { lista, paso };
}

function mesesDelPeriodo() {
  const porMes = new Map();
  for (const fila of estado.datos.mensual) {
    if (estado.anio !== "todos" && !fila.mes.startsWith(estado.anio)) continue;
    if (!porMes.has(fila.mes)) {
      porMes.set(fila.mes, { mes: fila.mes, t: aFecha(fila.mes), contratos: 0, total: 0, valores: GRUPOS.map(() => 0) });
    }
    const mes = porMes.get(fila.mes);
    const grupo = GRUPOS.findIndex((g) => g.origen.includes(fila.grupo_procedimiento));
    mes.valores[grupo] += fila.importe_mxn_real || 0;
    mes.total += fila.importe_mxn_real || 0;
    mes.contratos += fila.contratos;
  }
  return [...porMes.values()].sort((a, b) => a.t - b.t);
}

function dibujarMensual() {
  const nodo = figura("grafica-mensual", "Monto contratado por mes");
  nodo.querySelector(".grafica-subtitulo").textContent =
    "Miles de millones de pesos constantes (mmdp), por mes de inicio del contrato y tipo de procedimiento";
  const cuerpo = nodo.querySelector(".cuerpo");
  const meses = mesesDelPeriodo();

  const leyenda = crear("ul", { class: "leyenda" });
  for (const grupo of GRUPOS) {
    const item = crear("li");
    item.append(crear("span", { class: "clave-cuadro", style: `background:${grupo.color}` }), grupo.nombre);
    leyenda.append(item);
  }
  const lienzo = crear("div", { class: "lienzo" });
  cuerpo.replaceChildren(leyenda, lienzo);
  if (!meses.length) return;

  const ancho = Math.max(320, lienzo.clientWidth);
  const alto = Math.round(Math.min(340, Math.max(240, ancho * 0.36)));
  const margen = { arriba: 14, derecha: 8, abajo: 28, izquierda: 44 };
  const eje = marcas(Math.max(...meses.map((mes) => mes.total)));
  const yMax = eje.lista[eje.lista.length - 1];
  const paso = (ancho - margen.izquierda - margen.derecha) / meses.length;
  // Separación de 2 px entre columnas vecinas y entre segmentos.
  const grosor = Math.max(2, Math.min(34, paso - 2));
  const x = (i) => margen.izquierda + paso * i + (paso - grosor) / 2;
  const y = (v) => margen.arriba + (1 - v / yMax) * (alto - margen.arriba - margen.abajo);
  const decimalesEje = eje.paso >= 1e9 ? 0 : 1;

  const raiz = svg("svg", {
    viewBox: `0 0 ${ancho} ${alto}`,
    role: "img",
    tabindex: "0",
    "aria-label": "Monto contratado por mes. Usa las flechas izquierda y derecha para recorrer los meses.",
  });
  for (const valor of eje.lista) {
    raiz.append(svg("line", { class: valor === 0 ? "linea-eje" : "rejilla", x1: margen.izquierda, x2: ancho - margen.derecha, y1: y(valor), y2: y(valor) }));
    raiz.append(svg("text", { x: margen.izquierda - 8, y: y(valor) + 4, "text-anchor": "end" }, numero(valor / 1e9, decimalesEje)));
  }

  const resalte = svg("rect", { class: "columna-activa", y: margen.arriba, height: alto - margen.arriba - margen.abajo, width: paso, visibility: "hidden" });
  raiz.append(resalte);

  // Etiquetas del eje: el año en enero y, si caben, algunos meses.
  const cadaCuantos = [1, 2, 3, 6, 12].find((n) => (paso * n) >= 38) || 12;
  meses.forEach((mes, i) => {
    const fecha = new Date(mes.t);
    const esEnero = fecha.getUTCMonth() === 0;
    if (fecha.getUTCMonth() % cadaCuantos === 0) {
      const texto = esEnero ? String(fecha.getUTCFullYear()) : fmtMesCorto.format(mes.t).replace(".", "");
      raiz.append(svg("text", { x: x(i) + grosor / 2, y: alto - 8, "text-anchor": "middle" }, texto));
    }

    let base = 0;
    const ultimo = mes.valores.reduce((indice, valor, n) => (valor > 0 ? n : indice), -1);
    mes.valores.forEach((valor, n) => {
      if (valor <= 0) return;
      const arriba = y(base + valor);
      const altura = Math.max(0, y(base) - arriba - (n === ultimo ? 0 : 2));
      const radio = n === ultimo ? Math.min(4, grosor / 2, altura) : 0;
      // Solo el segmento de arriba lleva las esquinas redondeadas.
      const trazo = `M${x(i)} ${arriba + altura}V${arriba + radio}q0 ${-radio} ${radio} ${-radio}h${grosor - 2 * radio}q${radio} 0 ${radio} ${radio}V${arriba + altura}Z`;
      raiz.append(svg("path", { d: trazo, style: `fill:${GRUPOS[n].color}` }));
      base += valor;
    });
  });

  let indice = meses.length - 1;
  function mostrar(i) {
    indice = Math.max(0, Math.min(meses.length - 1, i));
    const mes = meses[indice];
    resalte.setAttribute("x", margen.izquierda + paso * indice);
    resalte.setAttribute("visibility", "visible");
    const caja = tooltip();
    caja.replaceChildren(crear("p", { class: "tooltip-fecha" }, fmtMes.format(mes.t)));
    GRUPOS.forEach((grupo, n) => {
      const fila = crear("div", { class: "tooltip-fila" });
      fila.append(crear("span", { class: "clave-cuadro", style: `background:${grupo.color}` }));
      fila.append(crear("strong", {}, mmdp(mes.valores[n])), crear("span", {}, grupo.nombre));
      caja.append(fila);
    });
    const total = crear("div", { class: "tooltip-fila tooltip-total" });
    total.append(crear("strong", {}, mmdp(mes.total)), crear("span", {}, `en ${numero(mes.contratos)} contratos`));
    caja.append(total);
    const marco = raiz.getBoundingClientRect();
    const escala = marco.width / ancho;
    colocarTooltip(marco.left + (margen.izquierda + paso * (indice + 0.5)) * escala, marco.top + margen.arriba * escala);
  }
  function ocultar() {
    resalte.setAttribute("visibility", "hidden");
    tooltip().hidden = true;
  }
  const zona = svg("rect", { x: margen.izquierda, y: margen.arriba, fill: "transparent", width: ancho - margen.izquierda - margen.derecha, height: alto - margen.arriba - margen.abajo });
  raiz.append(zona);
  zona.addEventListener("pointermove", (evento) => {
    const marco = raiz.getBoundingClientRect();
    const posicion = ((evento.clientX - marco.left) / marco.width) * ancho;
    mostrar(Math.floor((posicion - margen.izquierda) / paso));
  });
  zona.addEventListener("pointerleave", ocultar);
  raiz.addEventListener("focus", () => mostrar(indice));
  raiz.addEventListener("blur", ocultar);
  raiz.addEventListener("keydown", (evento) => {
    const salto = { ArrowLeft: -1, ArrowRight: 1, Home: -Infinity, End: Infinity }[evento.key];
    if (salto === undefined) return;
    evento.preventDefault();
    mostrar(indice + salto);
  });
  lienzo.replaceChildren(raiz);

  tabla(
    nodo,
    ["Mes", ...GRUPOS.map((grupo) => grupo.nombre), "Total", "Contratos"],
    [...meses].reverse().map((mes) => [fmtMes.format(mes.t), ...mes.valores.map((v) => mmdp(v, 2)), mmdp(mes.total, 2), numero(mes.contratos)]),
  );
}

// ---------- Rankings: barras horizontales ----------

function dibujarRanking({ id, titulo, subtitulo, filas, nombre, detalle, columnas }) {
  const nodo = figura(id, titulo);
  nodo.querySelector(".grafica-subtitulo").textContent = subtitulo;
  const lista = crear("ol", { class: "barras" });
  const maximo = Math.max(...filas.map((fila) => fila.importe_mxn_real), 1);

  for (const fila of filas) {
    const item = crear("li", { class: "barra-fila", tabindex: "0" });
    const pista = crear("div", { class: "barra-pista" });
    pista.append(
      crear("div", { class: "barra-marca", style: `width:${((fila.importe_mxn_real / maximo) * 78).toFixed(2)}%` }),
      crear("span", { class: "barra-valor" }, mmdp(fila.importe_mxn_real)),
    );
    item.append(crear("span", { class: "barra-nombre" }, nombre(fila)), pista);

    const mostrar = (x, y) => {
      const caja = tooltip();
      caja.replaceChildren(crear("p", { class: "tooltip-nombre" }, fila.nombre));
      for (const [valor, etiqueta] of detalle(fila)) {
        const linea = crear("div", { class: "tooltip-fila" });
        linea.append(crear("strong", {}, valor), crear("span", {}, etiqueta));
        caja.append(linea);
      }
      colocarTooltip(x, y);
    };
    item.addEventListener("pointermove", (evento) => mostrar(evento.clientX, evento.clientY + 12));
    item.addEventListener("pointerleave", () => (tooltip().hidden = true));
    item.addEventListener("focus", () => {
      const marco = item.getBoundingClientRect();
      mostrar(marco.left + marco.width / 3, marco.bottom + 4);
    });
    item.addEventListener("blur", () => (tooltip().hidden = true));
    lista.append(item);
  }
  nodo.querySelector(".cuerpo").replaceChildren(lista);
  tabla(nodo, columnas.map((columna) => columna[0]), filas.map((fila) => columnas.map((columna) => columna[1](fila))));
}

function dibujarRankings() {
  const periodo = estado.anio === "todos" ? "todos los años" : estado.anio;
  dibujarRanking({
    id: "grafica-instituciones",
    titulo: "Instituciones que más contratan",
    subtitulo: `Las 15 con mayor monto, en miles de millones de pesos constantes (mmdp), ${periodo}`,
    filas: estado.datos.instituciones[estado.anio] || [],
    nombre: (fila) => (fila.siglas ? `${fila.siglas} · ${fila.nombre}` : fila.nombre),
    detalle: (fila) => [
      [pesosTexto(fila.importe_mxn_real), "contratados"],
      [numero(fila.contratos), "contratos"],
      [`${numero(((fila.importe_adjudicacion_directa || 0) / fila.importe_mxn_real) * 100, 1)}%`, "del monto por adjudicación directa"],
    ],
    columnas: [
      ["Institución", (fila) => fila.nombre],
      ["Monto", (fila) => mmdp(fila.importe_mxn_real, 2)],
      ["Contratos", (fila) => numero(fila.contratos)],
      ["Adjudicación directa", (fila) => `${numero(((fila.importe_adjudicacion_directa || 0) / fila.importe_mxn_real) * 100, 1)}%`],
    ],
  });
  dibujarRanking({
    id: "grafica-proveedores",
    titulo: "Empresas con más monto contratado",
    subtitulo: `Las 15 con mayor monto, en miles de millones de pesos constantes (mmdp), ${periodo}`,
    filas: estado.datos.proveedores[estado.anio] || [],
    nombre: (fila) => fila.nombre,
    detalle: (fila) => [
      [pesosTexto(fila.importe_mxn_real), "contratados"],
      [numero(fila.contratos), "contratos"],
    ],
    columnas: [
      ["Empresa", (fila) => fila.nombre],
      ["Monto", (fila) => mmdp(fila.importe_mxn_real, 2)],
      ["Contratos", (fila) => numero(fila.contratos)],
    ],
  });
}

// ---------- Proveedores en el DENUE ----------

const porciento = (parte, total) => (total ? (parte / total) * 100 : 0);

// Tres barras de 0 a 100%: qué parte de las empresas, de sus contratos y de
// su monto se pudo encontrar en el DENUE. Es lo primero que hay que saber para
// leer las gráficas que siguen, porque solo hablan de esa parte.
function dibujarCobertura(resumen) {
  const nodo = figura("grafica-cobertura", "Empresas proveedoras encontradas en el DENUE");
  nodo.querySelector(".grafica-subtitulo").textContent =
    "El DENUE es el directorio de negocios del INEGI. Las empresas se buscan por su razón social; las personas físicas no se buscan";
  const filas = [
    {
      nombre: "De las empresas",
      valor: porciento(resumen.empresas_en_denue, resumen.empresas),
      detalle: `${numero(resumen.empresas_en_denue)} de ${numero(resumen.empresas)} empresas`,
    },
    {
      nombre: "De sus contratos",
      valor: porciento(resumen.contratos_en_denue, resumen.contratos),
      detalle: `${numero(resumen.contratos_en_denue)} de ${numero(resumen.contratos)} contratos`,
    },
    {
      nombre: "De su monto contratado",
      valor: porciento(resumen.importe_en_denue, resumen.importe_mxn_real),
      detalle: `${pesosTexto(resumen.importe_en_denue)} de ${pesosTexto(resumen.importe_mxn_real)}`,
    },
  ];
  const lista = crear("ul", { class: "barras" });
  for (const fila of filas) {
    const item = crear("li", { class: "barra-fila" });
    const pista = crear("div", { class: "barra-pista barra-pista-total" });
    pista.append(crear("div", { class: "barra-marca", style: `width:${fila.valor.toFixed(2)}%` }));
    const texto = crear("span", { class: "barra-nombre" }, fila.nombre);
    const valor = crear("div", { class: "barra-medida" });
    valor.append(pista, crear("span", { class: "barra-valor" }, `${numero(fila.valor, 1)}% · ${fila.detalle}`));
    item.append(texto, valor);
    lista.append(item);
  }
  nodo.querySelector(".cuerpo").replaceChildren(lista);
  tabla(nodo, ["Medida", "Encontrado en el DENUE", "Detalle"], filas.map((fila) => [fila.nombre, `${numero(fila.valor, 1)}%`, fila.detalle]));
}

function dibujarDenue() {
  const denue = estado.denue;
  if (!denue) return;
  const clave = estado.anio === "todos" ? null : Number(estado.anio);
  const resumen = denue.resumen.find((fila) => fila.anio === clave);
  if (!resumen) return;
  dibujarCobertura(resumen);

  const periodo = estado.anio === "todos" ? "todos los años" : estado.anio;
  const alcance = `Solo empresas encontradas en el DENUE, en miles de millones de pesos constantes (mmdp), ${periodo}`;
  const detalle = (fila) => [
    [pesosTexto(fila.importe_mxn_real), "contratados"],
    [numero(fila.empresas), "empresas"],
    [numero(fila.contratos), "contratos"],
  ];
  const columnas = (primera) => [
    [primera, (fila) => fila.nombre],
    ["Monto", (fila) => mmdp(fila.importe_mxn_real, 2)],
    ["Empresas", (fila) => numero(fila.empresas)],
    ["Contratos", (fila) => numero(fila.contratos)],
  ];
  dibujarRanking({
    id: "grafica-sectores",
    titulo: "A qué se dedican las empresas proveedoras",
    subtitulo: `Sector de la mayoría de sus establecimientos. ${alcance}`,
    filas: denue.sectores[estado.anio] || [],
    nombre: (fila) => fila.nombre,
    detalle,
    columnas: columnas("Sector"),
  });
  dibujarRanking({
    id: "grafica-entidades",
    titulo: "Dónde están las empresas proveedoras",
    subtitulo: `Entidad de sus establecimientos; las que tienen locales en más de una se agrupan aparte. ${alcance}`,
    filas: denue.entidades[estado.anio] || [],
    nombre: (fila) => fila.nombre,
    detalle,
    columnas: columnas("Entidad"),
  });
  dibujarRanking({
    id: "grafica-tamanos",
    titulo: "De qué tamaño son las empresas proveedoras",
    subtitulo: `Personal de su establecimiento más grande. ${alcance}`,
    filas: denue.tamanos[estado.anio] || [],
    nombre: (fila) => fila.nombre,
    detalle,
    columnas: columnas("Personal ocupado"),
  });
}

// ---------- Arranque ----------

function dibujarTodo() {
  dibujarTarjetas();
  dibujarMensual();
  dibujarRankings();
  dibujarDenue();
}

function armarFiltro() {
  const contenedor = document.getElementById("filtro-anio");
  const opciones = [["todos", "Todos"], ...estado.datos.anios.map((anio) => [String(anio), String(anio)])];
  for (const [valor, texto] of opciones) {
    const etiqueta = crear("label");
    const opcion = crear("input", { type: "radio", name: "anio", value: valor });
    opcion.checked = valor === estado.anio;
    opcion.addEventListener("change", () => {
      estado.anio = valor;
      dibujarTodo();
    });
    etiqueta.append(opcion, crear("span", {}, texto));
    contenedor.append(etiqueta);
  }
}

async function iniciar() {
  let datos;
  try {
    const respuesta = await fetch("data/contratos.json", { cache: "no-cache" });
    if (!respuesta.ok) throw new Error(`HTTP ${respuesta.status}`);
    datos = await respuesta.json();
  } catch (error) {
    const aviso = document.getElementById("aviso");
    aviso.textContent = "Todavía no hay datos de contratos. Genera el archivo con el comando «datos-mx demo» y vuelve a cargar la página.";
    aviso.hidden = false;
    return;
  }
  estado.datos = datos;

  if (datos.actualizado_en) {
    const fecha = new Intl.DateTimeFormat("es-MX", { dateStyle: "long", timeZone: "America/Mexico_City" }).format(new Date(datos.actualizado_en));
    document.getElementById("actualizado").textContent = `Última actualización: ${fecha}.`;
  }
  const total = datos.resumen.find((fila) => fila.anio === null);
  const base = datos.mes_base_inpc ? fmtMes.format(aFecha(datos.mes_base_inpc)) : "el último mes disponible";
  document.getElementById("nota-metodo").textContent =
    `Los montos están en pesos constantes de ${base}: se ajustan con el INPC para comparar años distintos, ` +
    "y los contratos en dólares se convierten con el tipo de cambio FIX del día de inicio (ambos de Banxico). " +
    `${numero(total.contratos_sin_convertir)} contratos en otras monedas o sin fecha válida no entran en los montos. ` +
    "Las personas físicas se cuentan en los totales, pero no se listan por nombre ni se publica su RFC.";

  // El cruce con el DENUE es opcional: sin su archivo, la página se queda con
  // lo de ComprasMX.
  try {
    const respuesta = await fetch("data/proveedores.json", { cache: "no-cache" });
    if (respuesta.ok) estado.denue = await respuesta.json();
  } catch (error) {
    estado.denue = null;
  }
  if (estado.denue) {
    const denue = estado.denue;
    const [anioEdicion, mesEdicion] = denue.edicion.split("-").map(Number);
    const edicion = fmtMes.format(Date.UTC(anioEdicion, mesEdicion - 1, 1));
    const nota = document.getElementById("nota-denue");
    nota.append(
      crear("strong", {}, "Fuente:"),
      " INEGI, Directorio Estadístico Nacional de Unidades Económicas (DENUE), ",
      crear("a", { href: denue.fuente_url }, `edición de ${edicion}`),
      `, con ${numero(denue.establecimientos)} establecimientos. ` +
        "El cruce con los proveedores es un cálculo propio: compara la razón social de cada empresa con la que publica el DENUE, " +
        `que solo la trae en ${numero(denue.establecimientos_con_razon_social)} establecimientos. ` +
        `Así se ligaron ${numero(denue.establecimientos_de_proveedores)} establecimientos a empresas proveedoras. ` +
        "Una empresa que no aparece puede existir con otro nombre o no tener un local registrado.",
    );
    nota.hidden = false;
  }

  armarFiltro();
  dibujarTodo();

  let pendiente;
  window.addEventListener("resize", () => {
    clearTimeout(pendiente);
    pendiente = setTimeout(dibujarMensual, 150);
  });
}

iniciar();
