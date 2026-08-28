// Подключение к WebSocket (wss если https)
const userId = window.CURRENT_USER_ID || '123'; // подставьте реальный user id
const wsUrl = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws?user_id=${encodeURIComponent(userId)}`;
const ws = new WebSocket(wsUrl);

ws.onopen = () => {
  console.log('WS connected');
};

ws.onmessage = (evt) => {
  try {
    const msg = JSON.parse(evt.data);
    if (msg.event === 'history.update') {
      // Обновите DOM (заменяет polling)
      updateHistoryUI(msg.data);
    } else {
      console.log('WS message', msg);
    }
  } catch (e) {
    console.error('WS parse error', e);
  }
};

ws.onclose = () => {
  console.log('WS closed — можно пробовать переподключение с backoff');
};
