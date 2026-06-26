// ===========================================================
// Revanagiri Computer & Security Systems — main.js
// Handles: mobile nav toggle, call popup modal, enquiry form AJAX
// ===========================================================

document.addEventListener('DOMContentLoaded', function () {

  // ---------- Mobile nav toggle ----------
  var navToggle = document.getElementById('navToggle');
  var mainNav = document.getElementById('mainNav');
  if (navToggle && mainNav) {
    navToggle.addEventListener('click', function () {
      var isOpen = mainNav.classList.toggle('open');
      navToggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
    });
  }

  // ---------- Call popup modal ----------
  var callBtn = document.getElementById('callBtn');
  var callModal = document.getElementById('callModal');
  var callModalClose = document.getElementById('callModalClose');

  function openCallModal() {
    if (callModal) {
      callModal.hidden = false;
      document.body.style.overflow = 'hidden';
    }
  }
  function closeCallModal() {
    if (callModal) {
      callModal.hidden = true;
      document.body.style.overflow = '';
    }
  }

  if (callBtn) callBtn.addEventListener('click', openCallModal);
  if (callModalClose) callModalClose.addEventListener('click', closeCallModal);
  if (callModal) {
    callModal.addEventListener('click', function (e) {
      if (e.target === callModal) closeCallModal();
    });
  }
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeCallModal();
  });

  // Any element with data-open-call also opens the modal (e.g. "Call to enquire" buttons)
  document.querySelectorAll('[data-open-call]').forEach(function (el) {
    el.addEventListener('click', function (e) {
      e.preventDefault();
      openCallModal();
    });
  });

  // ---------- Enquiry form (AJAX submit) ----------
  var enquiryForm = document.getElementById('enquiryForm');
  if (enquiryForm) {
    enquiryForm.addEventListener('submit', function (e) {
      e.preventDefault();

      var successBox = document.getElementById('enquirySuccess');
      var errorBox = document.getElementById('enquiryError');
      var submitBtn = enquiryForm.querySelector('button[type="submit"]');

      if (successBox) successBox.style.display = 'none';
      if (errorBox) errorBox.style.display = 'none';

      var payload = {
        name: enquiryForm.querySelector('[name="name"]').value.trim(),
        phone: enquiryForm.querySelector('[name="phone"]').value.trim(),
        email: enquiryForm.querySelector('[name="email"]') ? enquiryForm.querySelector('[name="email"]').value.trim() : '',
        message: enquiryForm.querySelector('[name="message"]') ? enquiryForm.querySelector('[name="message"]').value.trim() : '',
        product_interest: enquiryForm.querySelector('[name="product_interest"]') ? enquiryForm.querySelector('[name="product_interest"]').value.trim() : ''
      };

      if (!payload.name || !payload.phone) {
        if (errorBox) {
          errorBox.textContent = 'Please enter your name and phone number.';
          errorBox.style.display = 'block';
        }
        return;
      }

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = 'Sending...';
      }

      fetch('/api/enquiries', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
        .then(function (res) { return res.json().then(function (data) { return { ok: res.ok, data: data }; }); })
        .then(function (result) {
          if (result.ok) {
            if (successBox) {
              successBox.textContent = result.data.message || "Thank you! We'll call you back shortly.";
              successBox.style.display = 'block';
            }
            enquiryForm.reset();
          } else {
            if (errorBox) {
              errorBox.textContent = result.data.error || 'Something went wrong. Please try again or call us directly.';
              errorBox.style.display = 'block';
            }
          }
        })
        .catch(function () {
          if (errorBox) {
            errorBox.textContent = 'Could not reach the server. Please call us directly.';
            errorBox.style.display = 'block';
          }
        })
        .finally(function () {
          if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.textContent = 'Send Enquiry';
          }
        });
    });
  }

  // ---------- Category filter chips auto-submit (products page) ----------
  document.querySelectorAll('.cat-chip[data-category]').forEach(function (chip) {
    chip.addEventListener('click', function (e) {
      e.preventDefault();
      var url = new URL(window.location.href);
      url.searchParams.set('category', chip.getAttribute('data-category'));
      window.location.href = url.toString();
    });
  });

});
