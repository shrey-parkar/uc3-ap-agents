// Values come from infra/config.env (exported by scripts/lib.sh) and from deploy.sh,
// which works out the signed-in user, Event Grid availability and the image tag.
// No secrets here or anywhere else in the repository.
using 'main.bicep'

param prefix = readEnvironmentVariable('UC3_PREFIX', 'uc3ap')
param location = readEnvironmentVariable('UC3_LOCATION', 'southindia')
param foundryName = readEnvironmentVariable('UC3_FOUNDRY_NAME', 'accpayableproj')
param workerDeployment = readEnvironmentVariable('UC3_WORKER_DEPLOYMENT', 'gpt-5-mini')
param reasonerDeployment = readEnvironmentVariable('UC3_REASONER_DEPLOYMENT', 'gpt-5.4-mini')
param docIntelName = readEnvironmentVariable('UC3_DOCINT_NAME', 'acc-pay-proj-doc-int-777')
param acsDataLocation = readEnvironmentVariable('UC3_ACS_DATA_LOCATION', 'India')
param emailAllowList = readEnvironmentVariable('UC3_EMAIL_ALLOW_LIST', '')
param authMode = readEnvironmentVariable('UC3_AUTH_MODE', 'identity')
// Keys mode only. Set by deploy.sh in its own process (read from the running API app, or newly
// generated); never written to a file.
param jwtSigningKey = readEnvironmentVariable('UC3_JWT_SIGNING_KEY', '')

param sqlAdminLogin = readEnvironmentVariable('UC3_SQL_ADMIN_LOGIN', '')
param sqlAdminObjectId = readEnvironmentVariable('UC3_SQL_ADMIN_OBJECT_ID', '')
param enableEventGrid = bool(readEnvironmentVariable('UC3_ENABLE_EVENTGRID', 'false'))
param useAcrImages = bool(readEnvironmentVariable('UC3_USE_ACR_IMAGES', 'false'))
param imageTag = readEnvironmentVariable('UC3_IMAGE_TAG', 'latest')
