// Dashboard estático: lee data/datos.json (lo genera `datos-mx exportar`) y
// dibuja las tarjetas y las gráficas con SVG. No usa librerías ni servidor.
"use strict";

const SVG = "http://www.w3.org/2000/svg";
const MS_POR_DIA = 86400000;

// Qué series van en cada gráfica y con qué color. El color es fijo por serie.
const GRAFICAS = [
  {
    titulo: "Tipo de cambio FIX",
    subtitulo: "Pesos por dólar",
    decimales: 2,
    series: [{ clave: "fix", color: "var(--serie-1)" }],
  },
  {
    titulo: "Tasas de interés",
    subtitulo: "Porcentaje anual",
    decimales: 2,
    sufijo: "%",
    series: [
      { clave: "tasa_objetivo", color: "var(--serie-1)" },
      { clave: "tiie_28", color: "var(--serie-2)" },
      { clave: "tiie_fondeo", color: "var(--serie-3)" },
    ],
  },
  {
    titulo: "Inflación anual",
    subtitulo: "Variación porcentual del INPC contra el mismo mes del año anterior",
    decimales: 2,
    sufijo: "%",
    referencia: { valor: 3, nombre: "Objetivo de Banxico: 3%" },
    series: [
      { clave: "inflacion_anual", color: "var(--serie-1)" },
      { clave: "inflacion_subyacente_anual", color: "var(--serie-2)" },
    ],
  },
  {
    titulo: "Crecimiento del PIB",
    subtitulo: "Variación porcentual contra el mismo trimestre del año anterior, a precios de 2018. Fuente: INEGI",
    decimales: 1,
    sufijo: "%",
    referencia: { valor: 0, nombre: "Sin crecimiento" },
    series: [{ clave: "pib_variacion_anual", color: "var(--serie-1)" }],
  },
  {
    titulo: "Actividad económica (IGAE)",
    subtitulo: "Indicador Global de la Actividad Económica, índice 2018 = 100, serie original. Fuente: INEGI",
    decimales: 1,
    series: [{ clave: "igae", color: "var(--serie-1)" }],
  },
  {
    titulo: "Tasa de desocupación",
    subtitulo: "Porcentaje de la población económicamente activa. Fuente: INEGI",
    decimales: 2,
    sufijo: "%",
    series: [{ clave: "tasa_desocupacion", color: "var(--serie-1)" }],
  },
];

// Tarjetas de arriba. "relativo" compara en porcentaje; si no, en puntos porcentuales.
const TARJETAS = [
  { clave: "fix", unidad: "pesos por dólar", decimales: 2, relativo: true },
  { clave: "tasa_objetivo", unidad: "%", decimales: 2 },
  { clave: "inflacion_anual", unidad: "%", decimales: 2 },
  { clave: "inflacion_subyacente_anual", unidad: "%", decimales: 2 },
  { clave: "pib_variacion_anual", unidad: "%", decimales: 1 },
  { clave: "tasa_desocupacion", unidad: "%", decimales: 2 },
];

const estado = { datos: null, porClave: new Map(), anios: 5 };

// ---------- Formato ----------

const numero = (valor, decimales) =>
  valor.toLocaleString("es-MX", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });

const aFecha = (texto) => {
  const [anio, mes, dia] = texto.split("-").map(Number);
  return Date.UTC(anio, mes - 1, dia);
};

const fmtDia = new Intl.DateTimeFormat("es-MX", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const fmtMes = new Intl.DateTimeFormat("es-MX", { month: "long", year: "numeric", timeZone: "UTC" });
const fmtMesCorto = new Intl.DateTimeFormat("es-MX", { month: "short", timeZone: "UTC" });

const TRIMESTRES = ["1er", "2.º", "3er", "4.º"];

// Las series trimestrales están fechadas en el primer día del trimestre.
function fechaLegible(ms, frecuencia) {
  if (frecuencia === "trimestral") {
    const fecha = new Date(ms);
    return `${TRIMESTRES[Math.floor(fecha.getUTCMonth() / 3)]} trimestre de ${fecha.getUTCFullYear()}`;
  }
  return (frecuencia === "mensual" ? fmtMes : fmtDia).format(ms);
}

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

// ---------- Datos ----------

// Índice del último elemento <= objetivo en un arreglo ordenado (-1 si no hay).
function ultimoHasta(arreglo, objetivo) {
  let bajo = 0;
  let alto = arreglo.length - 1;
  let resultado = -1;
  while (bajo <= alto) {
    const medio = (bajo + alto) >> 1;
    if (arreglo[medio] <= objetivo) {
      resultado = medio;
      bajo = medio + 1;
    } else {
      alto = medio - 1;
    }
  }
  return resultado;
}

function recortar(serie, desde) {
  const inicio = ultimoHasta(serie.t, desde - 1) + 1;
  return { ...serie, t: serie.t.slice(inicio), v: serie.valores.slice(inicio) };
}

// ---------- Tarjetas ----------

function dibujarTarjetas() {
  const contenedor = document.getElementById("tarjetas");
  contenedor.replaceChildren();
  const indicadores = new Map(estado.datos.indicadores.map((fila) => [fila.clave, fila]));

  for (const tarjeta of TARJETAS) {
    const dato = indicadores.get(tarjeta.clave);
    if (!dato) continue;
    const articulo = crear("article", { class: "tarjeta" });
    articulo.append(crear("p", { class: "tarjeta-nombre" }, dato.nombre));

    const valor = crear("p", { class: "tarjeta-valor" }, numero(dato.valor, tarjeta.decimales));
    valor.append(crear("span", { class: "tarjeta-unidad" }, tarjeta.unidad));
    articulo.append(valor);

    const detalle = crear("p", { class: "tarjeta-detalle" });
    detalle.append(fechaLegible(aFecha(dato.fecha), dato.frecuencia));
    if (dato.valor_hace_un_anio !== null) {
      const cambio = tarjeta.relativo
        ? (dato.valor / dato.valor_hace_un_anio - 1) * 100
        : dato.valor - dato.valor_hace_un_anio;
      const signo = cambio > 0 ? "+" : cambio < 0 ? "−" : "";
      const unidad = tarjeta.relativo ? "%" : " pp";
      detalle.append(" · ");
      detalle.append(crear("strong", {}, `${signo}${numero(Math.abs(cambio), 2)}${unidad}`));
      detalle.append(" en un año");
    }
    articulo.append(detalle);
    contenedor.append(articulo);
  }
}

// ---------- Gráficas ----------

// Marcas "redondas" para el eje vertical (1, 2 o 5 por una potencia de 10).
function marcas(minimo, maximo, cuantas = 5) {
  const bruto = (maximo - minimo || 1) / cuantas;
  const potencia = 10 ** Math.floor(Math.log10(bruto));
  const paso = [1, 2, 5, 10].map((m) => m * potencia).find((p) => p >= bruto);
  const inicio = Math.floor(minimo / paso) * paso;
  const fin = Math.ceil(maximo / paso) * paso;
  const lista = [];
  for (let valor = inicio; valor <= fin + paso / 2; valor += paso) lista.push(Number(valor.toFixed(10)));
  return { lista, paso };
}

// Marcas del eje de fechas: años, o meses si el periodo es corto.
function marcasDeFecha(desde, hasta, ancho) {
  const maximo = Math.max(3, Math.floor(ancho / 70));
  const anioInicial = new Date(desde).getUTCFullYear();
  const anioFinal = new Date(hasta).getUTCFullYear();
  const lista = [];
  if ((hasta - desde) / MS_POR_DIA <= 800) {
    const meses = (hasta - desde) / MS_POR_DIA / 30.4;
    const paso = [1, 2, 3, 4, 6].find((p) => meses / p <= maximo) || 6;
    for (let anio = anioInicial; anio <= anioFinal; anio++) {
      for (let mes = 0; mes < 12; mes += paso) {
        const t = Date.UTC(anio, mes, 1);
        if (t < desde || t > hasta) continue;
        const texto = mes === 0 ? String(anio) : fmtMesCorto.format(t).replace(".", "");
        lista.push({ t, texto });
      }
    }
    return lista;
  }
  const anios = anioFinal - anioInicial + 1;
  const paso = [1, 2, 5, 10, 20].find((p) => anios / p <= maximo) || 20;
  for (let anio = Math.ceil(anioInicial / paso) * paso; anio <= anioFinal; anio += paso) {
    const t = Date.UTC(anio, 0, 1);
    if (t >= desde && t <= hasta) lista.push({ t, texto: String(anio) });
  }
  return lista;
}

function dibujarGrafica(figura, config, series) {
  const lienzo = figura.querySelector(".lienzo");
  const ancho = Math.max(320, lienzo.clientWidth);
  const alto = Math.round(Math.min(340, Math.max(240, ancho * 0.36)));
  const unaSola = series.length === 1;
  const margen = { arriba: 14, derecha: unaSola ? 58 : 16, abajo: 28, izquierda: 44 };
  const sufijo = config.sufijo || "";

  const desde = Math.min(...series.map((s) => s.t[0]));
  const hasta = Math.max(...series.map((s) => s.t[s.t.length - 1]));
  let minimo = Infinity;
  let maximo = -Infinity;
  for (const serie of series) {
    for (const valor of serie.v) {
      if (valor < minimo) minimo = valor;
      if (valor > maximo) maximo = valor;
    }
  }
  if (config.referencia) {
    minimo = Math.min(minimo, config.referencia.valor);
    maximo = Math.max(maximo, config.referencia.valor);
  }
  const eje = marcas(minimo, maximo);
  const yMin = eje.lista[0];
  const yMax = eje.lista[eje.lista.length - 1];
  const decimalesEje = eje.paso >= 1 ? 0 : eje.paso >= 0.1 ? 1 : 2;

  const x = (t) => margen.izquierda + ((t - desde) / (hasta - desde || 1)) * (ancho - margen.izquierda - margen.derecha);
  const y = (v) => margen.arriba + (1 - (v - yMin) / (yMax - yMin || 1)) * (alto - margen.arriba - margen.abajo);

  const raiz = svg("svg", {
    viewBox: `0 0 ${ancho} ${alto}`,
    role: "img",
    tabindex: "0",
    "aria-label": `${config.titulo}. Usa las flechas izquierda y derecha para recorrer las fechas.`,
  });

  // Rejilla y eje vertical
  for (const valor of eje.lista) {
    raiz.append(svg("line", { class: valor === yMin ? "linea-eje" : "rejilla", x1: margen.izquierda, x2: ancho - margen.derecha, y1: y(valor), y2: y(valor) }));
    raiz.append(svg("text", { x: margen.izquierda - 8, y: y(valor) + 4, "text-anchor": "end" }, numero(valor, decimalesEje) + sufijo));
  }
  // Eje de fechas
  for (const marca of marcasDeFecha(desde, hasta, ancho - margen.izquierda - margen.derecha)) {
    raiz.append(svg("text", { x: x(marca.t), y: alto - 8, "text-anchor": "middle" }, marca.texto));
  }

  // Línea de referencia, debajo de las series
  if (config.referencia) {
    const yRef = y(config.referencia.valor);
    raiz.append(svg("line", { class: "linea-referencia", x1: margen.izquierda, x2: ancho - margen.derecha, y1: yRef, y2: yRef }));
    raiz.append(svg("text", { class: "etiqueta-referencia", x: margen.izquierda + 4, y: yRef - 6 }, config.referencia.nombre));
  }

  // Series
  for (const serie of series) {
    let trazo = "";
    for (let i = 0; i < serie.t.length; i++) {
      trazo += `${i ? "L" : "M"}${x(serie.t[i]).toFixed(1)} ${y(serie.v[i]).toFixed(1)}`;
    }
    raiz.append(svg("path", { class: "linea-serie", d: trazo, style: `stroke:${serie.color}` }));
  }

  // Con una sola serie se etiqueta el último valor. Con varias, las líneas
  // terminan muy juntas y las etiquetas se encimarían: quedan la leyenda,
  // el recuadro al pasar el cursor y la tabla.
  if (unaSola) {
    const serie = series[0];
    const ultimo = serie.t.length - 1;
    raiz.append(svg("circle", { class: "punto", cx: x(serie.t[ultimo]), cy: y(serie.v[ultimo]), r: 4, style: `fill:${serie.color}` }));
    raiz.append(svg("text", { class: "etiqueta-final", x: x(serie.t[ultimo]) + 9, y: y(serie.v[ultimo]) + 4 }, numero(serie.v[ultimo], config.decimales) + sufijo));
  }

  // Capa interactiva: una línea vertical que se pega a la fecha más cercana
  const mira = svg("line", { class: "mira", y1: margen.arriba, y2: alto - margen.abajo, visibility: "hidden" });
  raiz.append(mira);
  const puntos = series.map((serie) => {
    const punto = svg("circle", { class: "punto", r: 4, style: `fill:${serie.color}`, visibility: "hidden" });
    raiz.append(punto);
    return punto;
  });
  const zona = svg("rect", {
    x: margen.izquierda, y: margen.arriba, fill: "transparent",
    width: ancho - margen.izquierda - margen.derecha, height: alto - margen.arriba - margen.abajo,
  });
  raiz.append(zona);

  const guia = series[0]; // sus fechas son las posiciones a las que se pega la mira
  const tooltip = document.getElementById("tooltip");
  let indice = guia.t.length - 1;

  function mostrar(i) {
    indice = Math.max(0, Math.min(guia.t.length - 1, i));
    const t = guia.t[indice];
    mira.setAttribute("x1", x(t));
    mira.setAttribute("x2", x(t));
    mira.setAttribute("visibility", "visible");

    tooltip.replaceChildren(crear("p", { class: "tooltip-fecha" }, fechaLegible(t, guia.frecuencia)));
    series.forEach((serie, n) => {
      // Cada serie muestra su dato más reciente a esa fecha.
      const j = ultimoHasta(serie.t, t);
      if (j < 0) {
        puntos[n].setAttribute("visibility", "hidden");
        return;
      }
      puntos[n].setAttribute("cx", x(serie.t[j]));
      puntos[n].setAttribute("cy", y(serie.v[j]));
      puntos[n].setAttribute("visibility", "visible");
      const fila = crear("div", { class: "tooltip-fila" });
      fila.append(crear("span", { class: "clave-linea", style: `background:${serie.color}` }));
      fila.append(crear("strong", {}, numero(serie.v[j], config.decimales) + sufijo));
      fila.append(crear("span", {}, serie.nombre));
      tooltip.append(fila);
    });

    tooltip.hidden = false;
    const caja = raiz.getBoundingClientRect();
    const escala = caja.width / ancho;
    const px = caja.left + x(t) * escala;
    const anchoTooltip = tooltip.offsetWidth;
    const izquierda = px + 14 + anchoTooltip > window.innerWidth ? px - 14 - anchoTooltip : px + 14;
    tooltip.style.left = `${Math.max(8, izquierda)}px`;
    tooltip.style.top = `${Math.max(8, caja.top + margen.arriba * escala)}px`;
  }

  function ocultar() {
    mira.setAttribute("visibility", "hidden");
    puntos.forEach((punto) => punto.setAttribute("visibility", "hidden"));
    tooltip.hidden = true;
  }

  zona.addEventListener("pointermove", (evento) => {
    const caja = raiz.getBoundingClientRect();
    const posicion = ((evento.clientX - caja.left) / caja.width) * ancho;
    const t = desde + ((posicion - margen.izquierda) / (ancho - margen.izquierda - margen.derecha)) * (hasta - desde);
    const i = ultimoHasta(guia.t, t);
    // De los dos vecinos, el más cercano al cursor.
    const cercano = i < guia.t.length - 1 && (i < 0 || guia.t[i + 1] - t < t - guia.t[i]) ? i + 1 : i;
    mostrar(cercano);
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
}

const FILAS_MAXIMAS = 500;

function dibujarTabla(figura, config, series) {
  const contenedor = figura.querySelector(".tabla-contenedor");
  const guia = series[0];
  const tabla = crear("table");
  const cabecera = crear("tr");
  cabecera.append(crear("th", { scope: "col" }, "Fecha"));
  series.forEach((serie) => cabecera.append(crear("th", { scope: "col" }, serie.nombre)));
  tabla.appendChild(crear("thead")).append(cabecera);

  const cuerpo = tabla.appendChild(crear("tbody"));
  const primera = Math.max(0, guia.t.length - FILAS_MAXIMAS);
  for (let i = guia.t.length - 1; i >= primera; i--) {
    const fila = crear("tr");
    fila.append(crear("td", {}, fechaLegible(guia.t[i], guia.frecuencia)));
    for (const serie of series) {
      const j = serie === guia ? i : serie.t.indexOf(guia.t[i]);
      fila.append(crear("td", {}, j < 0 ? "" : numero(serie.v[j], config.decimales) + (config.sufijo || "")));
    }
    cuerpo.append(fila);
  }
  contenedor.replaceChildren(tabla);
  if (primera > 0) {
    contenedor.append(crear("p", { class: "tabla-nota" }, `Se muestran las ${FILAS_MAXIMAS} fechas más recientes del periodo.`));
  }
}

function dibujarGraficas() {
  const contenedor = document.getElementById("graficas");
  const ultimaFecha = Math.max(...estado.datos.series.map((s) => s.t[s.t.length - 1]));
  const limite = new Date(ultimaFecha);
  limite.setUTCFullYear(limite.getUTCFullYear() - estado.anios);
  const desde = estado.anios ? limite.getTime() : -Infinity;

  GRAFICAS.forEach((config, n) => {
    const series = config.series
      .filter((s) => estado.porClave.has(s.clave))
      .map((s) => ({ ...recortar(estado.porClave.get(s.clave), desde), color: s.color }))
      .filter((s) => s.t.length > 1);

    let figura = contenedor.children[n];
    if (!figura) {
      figura = crear("figure", { class: "grafica" });
      const cabecera = crear("div", { class: "grafica-cabecera" });
      const titulos = crear("figcaption");
      titulos.append(crear("h2", {}, config.titulo), crear("p", { class: "grafica-subtitulo" }, config.subtitulo));
      const boton = crear("button", { class: "boton-tabla", type: "button", "aria-expanded": "false" }, "Ver tabla");
      cabecera.append(titulos, boton);
      figura.append(cabecera);

      if (config.series.length > 1) {
        const leyenda = crear("ul", { class: "leyenda" });
        for (const s of config.series) {
          if (!estado.porClave.has(s.clave)) continue;
          const item = crear("li");
          item.append(crear("span", { class: "clave-linea", style: `background:${s.color}` }), estado.porClave.get(s.clave).nombre);
          leyenda.append(item);
        }
        figura.append(leyenda);
      }
      const tabla = crear("div", { class: "tabla-contenedor", hidden: "" });
      figura.append(crear("div", { class: "lienzo" }), tabla);
      boton.addEventListener("click", () => {
        tabla.hidden = !tabla.hidden;
        boton.setAttribute("aria-expanded", String(!tabla.hidden));
        boton.textContent = tabla.hidden ? "Ver tabla" : "Ocultar tabla";
      });
      contenedor.append(figura);
    }
    if (!series.length) return;
    dibujarGrafica(figura, config, series);
    dibujarTabla(figura, config, series);
  });
}

// ---------- Arranque ----------

function avisar(mensaje) {
  const aviso = document.getElementById("aviso");
  aviso.textContent = mensaje;
  aviso.hidden = false;
}

async function iniciar() {
  let datos;
  try {
    const respuesta = await fetch("data/datos.json", { cache: "no-cache" });
    if (!respuesta.ok) throw new Error(`HTTP ${respuesta.status}`);
    datos = await respuesta.json();
  } catch (error) {
    avisar("Todavía no hay datos. Genera el archivo con el comando «datos-mx demo» y vuelve a cargar la página.");
    return;
  }

  for (const serie of datos.series) {
    serie.t = serie.fechas.map(aFecha);
    estado.porClave.set(serie.clave, serie);
  }
  estado.datos = datos;

  if (datos.actualizado_en) {
    const fecha = new Intl.DateTimeFormat("es-MX", { dateStyle: "long", timeZone: "America/Mexico_City" }).format(new Date(datos.actualizado_en));
    document.getElementById("actualizado").textContent = `Última actualización: ${fecha}.`;
  }

  dibujarTarjetas();
  dibujarGraficas();

  document.querySelectorAll('input[name="periodo"]').forEach((opcion) => {
    opcion.addEventListener("change", () => {
      estado.anios = Number(opcion.value);
      dibujarGraficas();
    });
  });

  let pendiente;
  window.addEventListener("resize", () => {
    clearTimeout(pendiente);
    pendiente = setTimeout(dibujarGraficas, 150);
  });
}

iniciar();
