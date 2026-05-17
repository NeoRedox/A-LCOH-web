/* Auto-attach Bootstrap collapse behavior to every .card with a direct
   .card-header + .card-body pair. Opt-out by adding "cc-no-collapse" to
   the .card element. Default state: expanded.

   Re-runs after HTMX swaps so partials get the same treatment without
   any template changes.

   Cyclomatic complexity per function: documented inline.
   Algorithmic complexity: O(C) where C = number of cards in the DOM. */
(function () {
  var SKIP_CLASSES = ['cc-no-collapse', 'card-principal'];
  var counter = 0;

  /* Decide whether a .card element should be enhanced.
     Cyclomatic complexity: 6
     Algorithmic complexity: O(1) */
  function shouldEnhance(card) {
    for (var i = 0; i < SKIP_CLASSES.length; i++) {
      if (card.classList.contains(SKIP_CLASSES[i])) return false;
    }
    if (card.closest('.modal')) return false;
    if (card.dataset.ccCollapseEnhanced === 'true') return false;
    var header = card.querySelector(':scope > .card-header');
    var body = card.querySelector(':scope > .card-body');
    if (!header || !body) return false;
    if (header.hasAttribute('data-bs-toggle')) return false;
    if (body.parentElement && body.parentElement.classList.contains('collapse')) {
      return false;
    }
    return true;
  }

  /* Wrap body in .collapse.show, wire header as toggle, append chevron.
     Cyclomatic complexity: 3
     Algorithmic complexity: O(1) */
  function enhanceCard(card) {
    if (!shouldEnhance(card)) return;
    var header = card.querySelector(':scope > .card-header');
    var body = card.querySelector(':scope > .card-body');

    counter += 1;
    var id = 'cc-collapse-' + counter + '-' + Math.random().toString(36).slice(2, 8);

    var wrapper = document.createElement('div');
    wrapper.className = 'collapse show';
    wrapper.id = id;
    body.parentNode.insertBefore(wrapper, body);
    wrapper.appendChild(body);

    header.setAttribute('data-bs-toggle', 'collapse');
    header.setAttribute('data-bs-target', '#' + id);
    header.setAttribute('role', 'button');
    header.setAttribute('aria-expanded', 'true');
    header.setAttribute('aria-controls', id);
    header.classList.add('cc-collapsible-header');

    if (!header.querySelector('.cc-chevron')) {
      var chev = document.createElement('i');
      chev.className = 'bi bi-chevron-down cc-chevron ms-auto';
      chev.setAttribute('aria-hidden', 'true');
      header.appendChild(chev);
    }

    /* Stop clicks on interactive children (buttons, links, inputs, selects,
       labels) from bubbling up to the header — otherwise Bootstrap collapse
       fires on every fullscreen-toggle / refresh / form interaction. */
    var interactive = header.querySelectorAll('button, a, input, select, textarea, label');
    for (var k = 0; k < interactive.length; k++) {
      interactive[k].addEventListener('click', function (e) { e.stopPropagation(); });
    }

    card.dataset.ccCollapseEnhanced = 'true';
  }

  /* Walk a subtree and enhance every eligible .card inside.
     Cyclomatic complexity: 1
     Algorithmic complexity: O(C) */
  function enhanceAll(root) {
    var scope = root || document;
    if (!scope.querySelectorAll) return;
    var cards = scope.querySelectorAll('.card');
    for (var i = 0; i < cards.length; i++) enhanceCard(cards[i]);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { enhanceAll(); });
  } else {
    enhanceAll();
  }

  document.body.addEventListener('htmx:afterSwap', function (evt) {
    enhanceAll(evt.detail && evt.detail.target ? evt.detail.target : document);
  });
})();
