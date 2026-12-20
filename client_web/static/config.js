// HBntory client configuration: the ONLY place that knows where the AI Query Service is.
// To point the page at another server, change apiUrl here (and connect-src in ../nginx.conf).
window.HBNTORY_CONFIG = Object.freeze({
  apiUrl: "http://localhost:8001/api/ask",
  timeoutSeconds: 300,      // the browser gives up after 5 minutes (local CPU models are slow)
  maxQuestionChars: 500,    // same limit as the server
});
