chrome.runtime.onMessage.addListener((msg, sender, reply) => { reply({pong: "bg-ok"}); });
