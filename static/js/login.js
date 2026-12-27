/* login.js - fills the form with a demo account. The user still has to sign in. */
"use strict";
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-user]");
  if (!button) return;
  document.querySelector("#username").value = button.dataset.user;
  document.querySelector("#password").value = button.dataset.pass;
  document.querySelector("#login-form .btn.primary").focus();
});
