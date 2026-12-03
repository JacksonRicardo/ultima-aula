document.querySelectorAll('[data-confirm-draw]').forEach((form) => {
  form.addEventListener('submit', (event) => {
    const number = form.dataset.confirmDraw;
    if (!window.confirm(`Realizar o ${number}º sorteio agora? O resultado será salvo.`)) {
      event.preventDefault();
      return;
    }
    const button = form.querySelector('button');
    button.disabled = true;
    button.textContent = 'Sorteando…';
  });
});

(() => {
  const dialog = document.getElementById('confirmation-dialog');
  if (!dialog) return;
  const accept = document.getElementById('confirmation-accept');
  const cancel = document.getElementById('confirmation-cancel');
  const confirmed = new WeakSet();
  let pendingForm = null;
  let pendingSubmitter = null;

  document.querySelectorAll('[data-confirm-action]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (confirmed.has(form)) {
        confirmed.delete(form);
        return;
      }
      event.preventDefault();
      if (dialog.open) return;
      pendingForm = form;
      pendingSubmitter = event.submitter;
      document.getElementById('confirmation-title').textContent = form.dataset.confirmTitle || 'Excluir participante?';
      document.getElementById('confirmation-description').textContent = form.dataset.confirmAction;
      document.getElementById('confirmation-preserved').hidden = !form.dataset.confirmPreserved;
      document.getElementById('confirmation-preserved-text').textContent = form.dataset.confirmPreserved || '';
      accept.textContent = form.dataset.confirmLabel || 'Sim, excluir';
      accept.disabled = false;
      document.documentElement.classList.add('confirmation-open');
      dialog.showModal();
      cancel.focus({preventScroll: true});
    });
  });

  accept.addEventListener('click', () => {
    if (!pendingForm || accept.disabled) return;
    accept.disabled = true;
    const form = pendingForm;
    const submitter = pendingSubmitter;
    const confirmation = form.querySelector('input[name="confirmation"]');
    if (confirmation) confirmation.value = 'yes';
    confirmed.add(form);
    dialog.close();
    form.requestSubmit(submitter || undefined);
  });
  cancel.addEventListener('click', () => dialog.close());
  document.getElementById('confirmation-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', (event) => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right ||
        event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
  });
  dialog.addEventListener('close', () => {
    document.documentElement.classList.remove('confirmation-open');
    pendingForm = null;
    pendingSubmitter = null;
  });
})();

document.querySelectorAll('[data-submit-lock]').forEach((form) => {
  form.addEventListener('submit', () => {
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = 'Confirmando…';
  });
});

window.addEventListener('pageshow', () => {
  document.querySelectorAll('[data-submit-lock] button:disabled').forEach((button) => {
    button.disabled = false;
    button.textContent = 'Confirmar minha presença ↗';
  });
});
