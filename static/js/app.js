document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-password]").forEach((password) => {
    const form = password.closest("form");
    const confirm = form?.querySelector("[data-confirm]");
    if (!confirm) return;

    const validatePasswordMatch = () => {
      confirm.setCustomValidity(
        confirm.value && confirm.value !== password.value
          ? "Passwords do not match."
          : "",
      );
    };

    password.addEventListener("input", validatePasswordMatch);
    confirm.addEventListener("input", validatePasswordMatch);
    password.addEventListener("change", validatePasswordMatch);
    confirm.addEventListener("change", validatePasswordMatch);
  });
});
