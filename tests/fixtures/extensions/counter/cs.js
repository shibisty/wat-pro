chrome.storage.local.get({counter: 0}, (r) => {
  const n = r.counter + 1;
  chrome.storage.local.set({counter: n}, () => {
    document.documentElement.dataset.watCounter = String(n);
  });
});
chrome.runtime.sendMessage({ping: 1}, (resp) => {
  if (resp) document.documentElement.dataset.watBg = resp.pong;
});
