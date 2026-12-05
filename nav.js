// nav.js
const NAV_HTML = `
<nav class="navbar">
  <ul class="nav-links">
    <li><a href="index.html">Home</a></li>
    <li><a href="blog.html">Blog</a></li>
    <li><a href="hobbies.html">Hobbies</a></li>
    <li><a href="resume.html">Resume</a></li>
    <li>
      <a href="https://substack.com/@lucyjcai" target="_blank" rel="noopener" aria-label="Substack">
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true" style="width:1em;height:1em;vertical-align:-0.125em;fill:currentColor;">
          <path d="M22.539 8.242H1.46V5.406h21.08v2.836zM1.46 10.812V24L12 18.11 22.54 24V10.812H1.46zM22.54 0H1.46v2.836h21.08V0z"/>
        </svg>
      </a>
    </li>
    <li>
      <a href="https://www.linkedin.com/in/lucy-cai/" target="_blank" aria-label="LinkedIn">
        <i class="fab fa-linkedin"></i>
      </a>
    </li>
    <li>
      <a href="https://github.com/lucyjcai" target="_blank" aria-label="GitHub">
        <i class="fab fa-github"></i>
      </a>
    </li>
  </ul>
</nav>
`;

// Fill the page's <header id="navbar-placeholder"> and mark the current page's link.
// Links are resolved against this script's folder, so they also work from pages inside media/.
(() => {
  const ph = document.getElementById('navbar-placeholder');
  if (!ph) return;
  const root = new URL('.', document.currentScript.src);
  ph.innerHTML = NAV_HTML;
  const current = location.pathname.replace(/\/$/, '/index.html');
  ph.querySelectorAll('.nav-links a[href$=".html"]').forEach(a => {
    a.href = new URL(a.getAttribute('href'), root);
    if (a.pathname === current) a.classList.add('active');
  });
})();
