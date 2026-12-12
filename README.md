# UrbanMind

UrbanMind is a cloud-backed project workbench for early-stage neighborhood planning. Create a city-improvement or new-community study, map a compact OpenStreetMap area, review mapped infrastructure, generate alternatives, estimate costs, compare options against a budget, and export a report.

## Run locally

From this project directory on Windows:

```powershell
.venv/Scripts/streamlit.exe run app.py
```

To create an environment from scratch:

```powershell
uv venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.venv/Scripts/streamlit.exe run app.py
```

Open the local URL printed by Streamlit. Projects are stored in Convex; cached OSM responses and graphs remain local in `.cache/osmnx/`. Existing JSON project files can be migrated with the command documented in the Convex setup section.

## Project workflow

1. Create a project with a location, project type, objectives, and budget.
2. Load a compact road-network map in **City Explorer**. New-community projects can draw and save a proposed site boundary, including undeveloped land.
3. Run **Analysis** for road-network measures. Loading supporting points and polygons (transit, facilities, parks, and optionally building footprints) is a separate action because public OSM queries can take a few minutes.
4. Generate three planning alternatives in **Design Studio**. Community alternatives estimate a land-use allocation and housing yield from the drawn site, population, density, and household assumptions. Quantities remain editable.
5. Review editable unit prices and low, expected, and high scenarios in **Cost Estimator**.
6. Inspect scope and budget feasibility in **Simulation Lab** and **Comparison**. The local optimizer ranks alternatives against selected objectives and the entered budget.
7. Optionally use NVIDIA NIM in **AI Planner** to generate bounded variations and rank options. Reports export as Markdown and JSON.

## Map data and performance

UrbanMind defaults to Berkeley as an example location. Enter either a place name or decimal `latitude, longitude` coordinates such as `37.8708, -122.2729`. The initial road import is a centered square: 800 m by default, with 1.5 km and 2.5 km options. Compact imports reduce network request size and are cached for 24 hours in Streamlit and in OSMnx's local HTTP cache.

The street graph uses OpenStreetMap through OSMnx and defaults to the North America service at [ovp.dresel.systems](https://ovp.dresel.systems/en/). Set `URBANMIND_OVERPASS_URL` to a compatible endpoint if you choose another one. First-time imports need internet access to OpenStreetMap place search and the configured Overpass instance. Public endpoints may be slow or unavailable. The supporting-feature query is intentionally separate from the road map; building footprints can be enabled but increase its response size substantially. The app shows progress and reports provider errors.

The project map combines the real OSM basemap, imported road centerlines and intersections, mapped building footprints, green areas, and facilities. In City Explorer, users can draw proposed roads or interchanges directly over the existing network and save them as a separate planning layer.

Keep map areas compact, avoid repeatedly requesting the same data, and follow the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/), [Overpass etiquette](https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances), and [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/). Map attribution is shown in the app and must be retained.

## Estimates and limitations

- Street length, intersections, connected components, and sidewalk/cycleway tags are measured from the imported drive graph. Missing tags do not prove infrastructure is absent.
- Transit, school, health, community, green-space, and building counts are mapped OSM features only. No timetable, route frequency, facility service area, parcel, or environmental inventory is connected.
- New-community housing, commercial buildings, streets, sidewalks, green space, schools, and public facilities use transparent editable quantity and unit-cost assumptions. Cost scenarios include land, engineering, planning, and contingency allowances. Defaults are illustrative USD estimates, not bids or contractor quotations.
- The current Simulation Lab compares proposed physical quantities and cost scenarios. It does not predict traffic volume, travel-time changes, queues, collisions, mode shift, ridership, or health impacts. SUMO integration is a future extension.
- Review site constraints, quantities, local prices, environmental conditions, utilities, and public input with qualified local professionals before making decisions.

## NVIDIA NIM

The sidebar supports Nemotron 3.5 Lightning (default), Nemotron 3.5 Bolt E4B, Nemotron 3 Nano 30B, or a custom model ID. Model availability depends on your NVIDIA account and endpoint. NVIDIA requests are made only when you click an AI action.

Create `.streamlit/secrets.toml` and set `NVIDIA_API_KEY = "your-key"`, or provide the key through the environment. The secrets file is git-ignored. `NVIDIA_NIM_BASE_URL` can point to a compatible private NIM endpoint.

AI design generation sends project type, objective labels, budget, local candidate quantities, and candidate costs. AI ranking sends the alternatives and objectives. Requests exclude the project name, location, and drawn boundary geometry. Returned candidate IDs and quantities are validated locally; AI explanations are advisory and must be reviewed.

## Account sign-in

UrbanMind supports Google and passwordless email sign-in through OIDC and verifies the signed identity token in Convex. Projects are scoped to the authenticated account, not to a shared application key.

1. Create a Google OAuth web application and, if you want email sign-in, an Auth0 application with passwordless email enabled. Add these callback URLs to each provider:

   ```text
   http://localhost:8501/oauth2callback
   https://your-app.streamlit.app/oauth2callback
   ```

2. Configure `.streamlit/secrets.toml` for local use or add the same values to Streamlit Community Cloud's **Settings → Secrets**:

   ```toml
   [auth]
   redirect_uri = "http://localhost:8501/oauth2callback"
   cookie_secret = "a-long-random-secret"
   expose_tokens = "id"

   [auth.google]
   client_id = "your-google-client-id"
   client_secret = "your-google-client-secret"
   server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

   [auth.email]
   client_id = "your-auth0-client-id"
   client_secret = "your-auth0-client-secret"
   server_metadata_url = "https://your-tenant.auth0.com/.well-known/openid-configuration"

   [auth.emailsignup]
   client_id = "your-auth0-client-id"
   client_secret = "your-auth0-client-secret"
   server_metadata_url = "https://your-tenant.auth0.com/.well-known/openid-configuration"
   client_kwargs = { "screen_hint" = "signup" }

   CONVEX_URL = "https://your-deployment.convex.cloud"
   GOOGLE_CLIENT_ID = "your-google-client-id"
   AUTH0_DOMAIN = "https://your-tenant.auth0.com"
   AUTH0_CLIENT_ID = "your-auth0-client-id"
   ```

3. Set the provider IDs in the Convex deployment:

   ```powershell
   npm run convex:dev
   # Local: add GOOGLE_CLIENT_ID to .env.local

   npx convex env set GOOGLE_CLIENT_ID your-google-client-id
   npx convex env set AUTH0_DOMAIN https://your-tenant.auth0.com
   npx convex env set AUTH0_CLIENT_ID your-auth0-client-id
   ```

4. Deploy the Convex functions with `npm run convex:deploy`, then restart Streamlit. Users must sign in before projects can be listed or saved.

## Checks

Run the automated local suite without contacting external services:

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -v
```

The suite covers startup, project creation and persistence, all workspace pages, route calculations, drawn boundary area, analysis, planners, cost scenarios, optimization, reports, and mocked NVIDIA responses.

## Cloud later

The app uses Convex for project storage and requires a Convex deployment and internet access. Local JSON files are migration sources only and are no longer used for active project saves.

### Configure Convex for local use

1. Install the JavaScript CLI dependency with `npm install` (Node.js 22 or newer is required for the Convex CLI).
2. Run `npm run convex:dev`. On first setup, choose **Start without an account (run Convex locally)**. Keep this command running while you use UrbanMind; it serves the local database and watches the functions in `convex/`.
3. Add the local deployment URL from `.env.local` to `.streamlit/secrets.toml`:

   ```toml
   CONVEX_URL = "http://127.0.0.1:3210"
   ```

   Convex data is stored on this computer under `.convex/`. The local backend must be running before Streamlit starts.
4. Restart Streamlit. New projects and edits will be saved to Convex.

Existing `.urbanmind/projects/*.json` files are never uploaded automatically. After signing in locally, UrbanMind shows an **Import local projects** action that copies them into the signed-in account and retains the original files. Imports skip identical projects and stop on conflicts. Each Convex project is limited to a conservative 900 KB payload; raw road graphs and map caches remain local.

For a future private Vercel deployment, deploy the Convex functions with `npm run convex:deploy` using a production `CONVEX_DEPLOY_KEY`. Live traffic remains unconfigured until a provider is selected; the Convex project store does not change OSM/Overpass road-network imports.

## Code layout

`projects/` owns local project storage. `data/` loads bounded OSM road and supporting layers. `analysis/` measures network and identifies evidence-based needs. `planning/` produces project alternatives. `design/` validates site geometry and handles quantity edits. `costs/` estimates transparent scenarios. `simulation/` compares physical quantities and budgets. `agent/` contains the local optimizer and optional NVIDIA NIM integration. `reports/` exports project studies. `visualization/` renders maps. `tests/` exercises the local workflows.


## Features to be added:
Traffic impact support.
Better maps.
Road closures and how they affect it.
Live view of buildings and new buildings to be constructed.
Maybe sign in feature.