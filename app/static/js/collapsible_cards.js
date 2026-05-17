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

    /* Group the chevron + any pre-existing right-side controls (fullscreen
       button, refresh, select, etc.) in a single flex container that sits
       flush against the right edge with consistent spacing. Without this,
       headers that mix d-flex + justify-content-between + an injected
       chevron end up with the original buttons stranded next to the title
       (because justify-content-between distributes 3 unequal-width items
       awkwardly). */
    if (!header.querySelector('.cc-chevron')) {
      var actions = header.querySelector(':scope > .cc-card-actions');
      if (!actions) {
        actions = document.createElement('div');
        actions.className = 'cc-card-actions d-flex align-items-center gap-2 ms-auto';
        /* Move every non-title child (anything after the first element) into
           the new container, preserving order. The first child is the title
           (span or text node); everything after is a control. */
        var movable = [];
        for (var n = 0; n < header.children.length; n++) {
          if (n > 0) movable.push(header.children[n]);
        }
        for (var m = 0; m < movable.length; m++) {
          movable[m].classList.remove('ms-auto');  // strip stale auto-margins
          actions.appendChild(movable[m]);
        }
        header.appendChild(actions);
      }
      var chev = document.createElement('i');
      chev.className = 'bi bi-chevron-down cc-chevron';
      chev.setAttribute('aria-hidden', 'true');
      actions.appendChild(chev);

      /* Stop clicks anywhere inside the actions group from bubbling up to
         the header (which would otherwise trigger Bootstrap's collapse
         toggle, so a single click on the fullscreen button would BOTH
         expand the chart AND collapse the card). The chevron is the
         exception: its click MUST propagate so the collapse fires. */
      actions.addEventListener('click', function (e) {
        if (e.target && (
              e.target.classList.contains('cc-chevron') ||
              (e.target.closest && e.target.closest('.cc-chevron')))) {
          return;
        }
        e.stopPropagation();
      });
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
