"""Sección "Cursos" de la página del panel. Usa pedir(), boton() y aviso() de PAGINA_PANEL (panel.py).

Los datos se escriben siempre con textContent, nunca como HTML. Las cadenas son "raw" para que Python no
convierta los \\n de JavaScript en saltos de línea reales.
"""

HTML_CURSOS = r"""<section id="vista-cursos" hidden>
<h1>Cursos</h1>
<details class="caso">
  <summary>Agregar un curso</summary>
  <label class="campo">Nombre que ve el cliente <input id="nuevo-nombre" maxlength="200"></label>
  <label class="campo">Id (minúsculas, números y guiones) <input id="nuevo-id" maxlength="80"></label>
  <label class="campo">Otras formas de nombrarlo, separadas por coma (opcional) <input id="nuevo-alias"></label>
  <button id="nuevo-guardar" type="button">Agregar curso</button>
  <p class="detalle">El curso empieza sin aprobar: el bot no lo usa hasta que complete la ficha y lo apruebe.</p>
</details>
<div id="cursos"><p>Escriba el token y pulse Cargar.</p></div>
</section>"""

JS_CURSOS = r"""
  var cursosEl = document.getElementById("cursos");
  var ETIQUETAS_FICHA = { precio: "Precio", inicio: "Inicio", horario: "Horario", modalidad: "Modalidad",
    duracion: "Duración", certificado: "Certificado", requisitos: "Requisitos", ubicacion: "Ubicación (opcional)" };
  var ROLES = [["brochure", "Brochure (PDF, hasta 100 MB)", ".pdf"],
    ["video", "Video (MP4, hasta 16 MB; un PDF solo como prueba)", ".mp4,.pdf"]];
  var cursos = [];
  var abiertos = {};
  var borradores = {};  // lo escrito en la ficha y aún no guardado, por curso

  function elemento(tipo, texto, clase) {
    var e = document.createElement(tipo);
    if (texto) { e.textContent = texto; }
    if (clase) { e.className = clase; }
    return e;
  }

  function campo(etiqueta, tipo) {
    var l = elemento("label", etiqueta + " ", "campo");
    var i = document.createElement("input");
    if (tipo) { i.type = tipo; }
    l.appendChild(i);
    return { etiqueta: l, entrada: i };
  }

  function rutaCurso(id, resto) { return "/panel/cursos/" + encodeURIComponent(id) + resto; }

  function recibirCurso(datos, hecho) {
    var i = cursos.findIndex(function (c) { return c.id === datos.curso.id; });
    if (i < 0) { cursos.push(datos.curso); } else { cursos[i] = datos.curso; }
    renderCursos();
    aviso(hecho + (datos.quedo_sin_aprobar ? " El curso QUEDÓ SIN APROBAR: revíselo y apruébelo otra vez." : ""));
  }

  function guardarFicha(curso) {
    var cambios = borradores[curso.id] || {};
    var campos = Object.keys(cambios);
    if (!campos.length) { aviso("No hay cambios en la ficha."); return; }
    var quedo = false;
    campos.reduce(function (previo, nombre) {
      return previo.then(function () {
        return pedir("POST", rutaCurso(curso.id, "/ficha"), { campo: nombre, valor: cambios[nombre] });
      }).then(function (datos) {
        delete cambios[nombre];
        quedo = quedo || datos.quedo_sin_aprobar;
        recibirCurso({ curso: datos.curso, quedo_sin_aprobar: quedo }, "Ficha guardada.");
      }).catch(function (e) {
        throw e.deCampo ? e : Object.assign(new Error(ETIQUETAS_FICHA[nombre] + ": " + e.message), { deCampo: true });
      });
    }, Promise.resolve()).catch(function (e) { aviso(e.message); });
  }

  function cambiar(promesa, hecho) {
    return promesa.then(function (datos) { recibirCurso(datos, hecho); }).catch(function (e) { aviso(e.message); });
  }

  function seccionFicha(curso, div) {
    div.appendChild(elemento("h3", "Ficha"));
    Object.keys(curso.ficha).forEach(function (nombre) {
      var c = campo(ETIQUETAS_FICHA[nombre] || nombre);
      var borrador = (borradores[curso.id] || {})[nombre];
      c.entrada.maxLength = 2000;
      c.entrada.value = borrador === undefined ? curso.ficha[nombre] : borrador;
      c.entrada.addEventListener("input", function () {
        var mios = borradores[curso.id] = borradores[curso.id] || {};
        if (c.entrada.value === curso.ficha[nombre]) { delete mios[nombre]; } else { mios[nombre] = c.entrada.value; }
      });
      div.appendChild(c.etiqueta);
    });
    div.appendChild(boton("Guardar ficha", function () { guardarFicha(curso); }));
  }

  function seccionPromociones(curso, div) {
    div.appendChild(elemento("h3", "Promociones"));
    if (!curso.promociones.length) { div.appendChild(elemento("p", "Ninguna.", "detalle")); }
    curso.promociones.forEach(function (p) {
      var fila = elemento("div", p.texto + " (" + (p.vence ? "vence " + p.vence : "sin fecha") +
        (p.vigente ? "" : ", YA VENCIÓ") + ") ", "mensaje");
      fila.appendChild(boton("Quitar", function () {
        if (!window.confirm("¿Quitar esta promoción?\n\n" + p.texto)) { return; }
        cambiar(pedir("POST", rutaCurso(curso.id, "/promociones/quitar"), { texto: p.texto }), "Promoción quitada.");
      }));
      div.appendChild(fila);
    });
    var texto = campo("Texto de la promoción nueva");
    var vence = campo("Último día en que vale", "date");
    texto.entrada.maxLength = 1000;
    div.appendChild(texto.etiqueta);
    div.appendChild(vence.etiqueta);
    div.appendChild(boton("Agregar promoción", function () {
      if (!vence.entrada.value) { aviso("Ponga el último día en que vale la promoción."); return; }
      cambiar(pedir("POST", rutaCurso(curso.id, "/promociones"),
        { texto: texto.entrada.value, vence: vence.entrada.value }), "Promoción agregada.");
    }));
  }

  function seccionMateriales(curso, div) {
    div.appendChild(elemento("h3", "Materiales"));
    ROLES.forEach(function (rol) {
      var actual = curso.archivos[rol[0]];
      var c = campo(rol[1], "file");
      c.entrada.accept = rol[2];
      div.appendChild(c.etiqueta);
      var estado = "Sin archivo.";
      if (actual) {
        estado = "Actual: " + actual.nombre;
        if (actual.bytes) {
          estado += " (" + (actual.bytes / 1e6).toFixed(2) + " MB, cargado el " +
            new Date(actual.modificado * 1000).toLocaleString("es-PE") + ")";
        }
        if (actual.problema) { estado += ". Atención: " + actual.problema; }
      }
      div.appendChild(elemento("div", estado, "detalle"));
      var subir = boton("Cargar " + rol[0], function () {
        var archivo = c.entrada.files[0];
        if (!archivo) { aviso("Elija primero un archivo."); return; }
        subir.disabled = true;
        aviso("Cargando " + archivo.name + "...");
        cambiar(pedir("POST", rutaCurso(curso.id, "/materiales/" + rol[0]) + "?nombre=" +
          encodeURIComponent(archivo.name), archivo), "Archivo cargado.").then(function () { subir.disabled = false; });
      });
      div.appendChild(subir);
    });
  }

  function seccionAprobar(curso, div) {
    div.appendChild(elemento("h3", "Aprobación"));
    if (curso.aprobado) {
      div.appendChild(elemento("p", "Aprobado. Si cambia algo que ve el cliente, tendrá que aprobarlo otra vez.", "detalle"));
      return;
    }
    var zona = elemento("div");
    div.appendChild(boton("Revisar para aprobar", function () {
      if (Object.keys(borradores[curso.id] || {}).length) { aviso("Guarde primero los cambios de la ficha."); return; }
      pedir("GET", rutaCurso(curso.id, "/revision")).then(function (r) {
        aviso("");
        zona.textContent = "";
        zona.appendChild(elemento("div", r.ficha, "resumen revision"));
        if (r.problemas.length) {
          zona.appendChild(elemento("p", "Todavía no se puede aprobar:"));
          var lista = document.createElement("ul");
          r.problemas.forEach(function (p) { lista.appendChild(elemento("li", p)); });
          zona.appendChild(lista);
          return;
        }
        zona.appendChild(elemento("p", "Lea la ficha: es lo que el bot dirá a los clientes."));
        zona.appendChild(boton("Está correcta, aprobar", function () {
          cambiar(pedir("POST", rutaCurso(curso.id, "/aprobar"), { huella: r.huella }), "Curso aprobado.");
        }));
      }).catch(function (e) { aviso(e.message); });
    }));
    div.appendChild(zona);
  }

  function renderCursos() {
    cursosEl.textContent = "";
    if (!cursos.length) { cursosEl.appendChild(elemento("p", "No hay cursos.")); return; }
    cursos.forEach(function (curso) {
      var div = elemento("details", "", "caso");
      div.open = !!abiertos[curso.id];
      div.addEventListener("toggle", function () { abiertos[curso.id] = div.open; });
      var titulo = elemento("summary", curso.nombre + " (" + curso.id + ") ");
      titulo.appendChild(elemento("strong", curso.aprobado ? "Aprobado" : "Sin aprobar", curso.aprobado ? "ok" : "falta"));
      if (curso.por_definir.length) {
        titulo.appendChild(document.createTextNode(" · faltan " + curso.por_definir.length + " datos"));
      }
      div.appendChild(titulo);
      if (curso.pendiente_de_reinicio) { div.appendChild(elemento("p", curso.pendiente_de_reinicio, "reinicio")); }
      seccionFicha(curso, div);
      seccionPromociones(curso, div);
      seccionMateriales(curso, div);
      seccionAprobar(curso, div);
      cursosEl.appendChild(div);
    });
  }

  function cargarCursos() {
    pedir("GET", "/panel/cursos").then(function (datos) { cursos = datos.cursos; renderCursos(); })
      .catch(function (e) { aviso(e.message); });
  }

  var nuevoNombre = document.getElementById("nuevo-nombre");
  var nuevoId = document.getElementById("nuevo-id");
  var nuevoAlias = document.getElementById("nuevo-alias");
  nuevoNombre.addEventListener("change", function () {
    if (nuevoId.value) { return; }
    nuevoId.value = nuevoNombre.value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
      .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  });
  document.getElementById("nuevo-guardar").addEventListener("click", function () {
    var alias = nuevoAlias.value.split(",").map(function (a) { return a.trim(); }).filter(Boolean);
    pedir("POST", "/panel/cursos", { id: nuevoId.value, nombre: nuevoNombre.value, alias: alias })
      .then(function (datos) {
        abiertos[datos.curso.id] = true;
        nuevoNombre.value = nuevoId.value = nuevoAlias.value = "";
        recibirCurso(datos, "Curso agregado sin aprobar. Complete la ficha.");
      })
      .catch(function (e) { aviso(e.message); });
  });

  function mostrarVista(cual) {
    document.getElementById("vista-chats").hidden = cual !== "chats";
    document.getElementById("vista-cursos").hidden = cual !== "cursos";
  }
  document.getElementById("ver-chats").addEventListener("click", function () { mostrarVista("chats"); });
  document.getElementById("ver-cursos").addEventListener("click", function () { mostrarVista("cursos"); });
  document.getElementById("cargar").addEventListener("click", cargarCursos);
"""
