// Preloaded before Cube. Cube has no setting for its listen address, and development mode has
// no authentication, so keep its HTTP server off the network.
const http = require('http');

const { listen } = http.Server.prototype;
http.Server.prototype.listen = function listenLocally(port, ...rest) {
  return listen.call(this, Number(port), '127.0.0.1', ...rest);
};
