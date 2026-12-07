chrome.storage.local.get({counter: 0}, (r) => { document.getElementById("v").textContent = "count " + r.counter; });
