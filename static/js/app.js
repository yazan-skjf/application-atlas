document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-live-validation]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      let valid = true;

      form.querySelectorAll("[required]").forEach((field) => {
        field.setAttribute("aria-invalid", "false");
        if (!field.checkValidity()) {
          field.setAttribute("aria-invalid", "true");
          valid = false;
        }
      });

      const password = form.querySelector("[data-password]");
      const confirm = form.querySelector("[data-confirm]");
      if (password && confirm && password.value !== confirm.value) {
        confirm.setCustomValidity("Passwords do not match.");
        confirm.setAttribute("aria-invalid", "true");
        valid = false;
      } else if (confirm) {
        confirm.setCustomValidity("");
      }

      if (!valid) {
        event.preventDefault();
        form.querySelector('[aria-invalid="true"]')?.focus();
      }
    });

    form.querySelectorAll("input").forEach((field) => {
      field.addEventListener("input", () => {
        field.setCustomValidity("");
        field.setAttribute("aria-invalid", String(!field.checkValidity()));
      });
    });
  });
});
