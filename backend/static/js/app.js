// TRAZA: comportamiento común de todas las páginas.
//
// Las plantillas no llevan manejadores en línea (onclick, onchange, onsubmit): una
// política de seguridad de contenido (CSP) estricta los bloquearía. En su lugar usan
// atributos data-* que este archivo atiende con delegación de eventos:
//
//   data-autosubmit        en un campo: el filtro se aplica apenas cambia el valor.
//   data-confirm           en un formulario: pide confirmación antes de enviarlo.
//   data-print             en un botón: imprime la página.
//   data-toggle-password   en un botón: muestra u oculta la contraseña del campo
//                          cuyo id indica (botón «Mostrar» del inicio de sesión).
//
// Además, un formulario POST muestra que se está enviando y no se envía dos veces.
(() => {
  "use strict";

  // Si el envío no termina (red caída), el botón vuelve a quedar disponible
  const SENDING_TIMEOUT_MS = 10000;

  function submitForm(form) {
    // requestSubmit dispara el evento submit (y las validaciones); submit() no
    if (typeof form.requestSubmit === "function") form.requestSubmit();
    else form.submit();
  }

  function markSending(form, button) {
    form.dataset.sending = "true";
    if (button) {
      button.classList.add("is-sending");
      button.setAttribute("aria-disabled", "true");
    }
    window.setTimeout(() => releaseForm(form), SENDING_TIMEOUT_MS);
  }

  function releaseForm(form) {
    delete form.dataset.sending;
    form.querySelectorAll(".is-sending").forEach((button) => {
      button.classList.remove("is-sending");
      button.removeAttribute("aria-disabled");
    });
  }

  document.addEventListener("change", (event) => {
    const field = event.target.closest("[data-autosubmit]");
    if (field && field.form) submitForm(field.form);
  });

  // El nombre accesible queda fijo («Mostrar contraseña»); aria-pressed dice si está a la vista
  function togglePassword(button) {
    const field = document.getElementById(button.dataset.togglePassword);
    if (!field) return;
    const show = field.type === "password";
    field.type = show ? "text" : "password";
    button.textContent = show ? "Ocultar" : "Mostrar";
    button.setAttribute("aria-pressed", String(show));
  }

  // Los botones «Mostrar» vienen ocultos: sin JavaScript no harían nada
  document.querySelectorAll("[data-toggle-password]").forEach((button) => {
    button.hidden = false;
  });

  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-print]")) window.print();
    const toggle = event.target.closest("[data-toggle-password]");
    if (toggle) togglePassword(toggle);
  });

  document.addEventListener("submit", (event) => {
    const form = event.target;
    // Otro script ya se encargó del envío (por ejemplo, los filtros del monitoreo)
    if (event.defaultPrevented || !(form instanceof HTMLFormElement)) return;

    const question = form.dataset.confirm;
    if (question && !window.confirm(question)) {
      event.preventDefault();
      return;
    }

    if (form.method.toLowerCase() !== "post") return;
    // Segundo clic mientras el primero viaja: se ignora para no registrar dos veces
    if (form.dataset.sending) {
      event.preventDefault();
      return;
    }
    // Sin el atributo disabled: un botón deshabilitado no enviaría su valor (Sí o No)
    markSending(form, event.submitter);
  });

  // Al volver con «Atrás», el navegador puede reusar la página guardada con el botón girando
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) document.querySelectorAll("form[data-sending]").forEach(releaseForm);
  });
})();
