// Cube configuration. It names no domain, so that adding or deleting one never edits it.
const crypto = require('crypto');
const path = require('path');
const { FileRepository } = require('@cubejs-backend/shared');

// The marts the pipeline published. Cube reads these files and never opens the warehouse,
// which would stop dbt writing to it.
const published = (
  process.env.ANALYTICS_PUBLISHED || path.join(__dirname, '..', 'data', 'published')
).replace(/\\/g, '/');

// Cube runs in production mode, on one local port. Development mode would start Cube Store,
// which listens on the network, and a playground that can write files. Only pre-aggregations
// need Cube Store, and there are none.
process.env.CUBEJS_CACHE_AND_QUEUE_DRIVER ||= 'memory';
process.env.CUBEJS_EXTERNAL_DEFAULT ||= 'false';
// Required in production mode, though nothing is checked against it.
process.env.CUBEJS_API_SECRET ||= crypto.randomBytes(32).toString('hex');

const repository = new FileRepository('model');
// Tests serve a model of their own.
if (process.env.ANALYTICS_MODEL) {
  repository.localPath = () => process.env.ANALYTICS_MODEL;
}

// Ownership files and checks sit beside the models, and Cube must not read them.
const isModel = (fileName) => {
  const parts = fileName.split(/[\\/]/);
  return /\.ya?ml$/.test(fileName) && !parts.includes('tests') && !parts.includes('ownership.yml');
};

module.exports = {
  driverFactory: () => ({
    type: 'duckdb',
    initSql: `SET file_search_path = '${published.replace(/'/g, "''")}'`,
  }),
  repositoryFactory: () => ({
    localPath: () => repository.localPath(),
    dataSchemaFiles: async (includeDependencies) => {
      const files = await repository.dataSchemaFiles(includeDependencies);
      return files.filter((file) => isModel(file.fileName));
    },
  }),
  // Anyone who can reach the port may query: it is bound to this machine only (localhost.js).
  checkAuth: (request) => {
    request.securityContext = {};
  },
  telemetry: false,
  scheduledRefreshTimer: false,
};
