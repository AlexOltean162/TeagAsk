# TeagAsk - Teagasc AI Knowledge Assistant

TeagAsk is an AI-powered assistant that provides answers about Irish agriculture using Teagasc's research papers and website content. Built with a knowledge graph architecture using Graphiti/FalkorDB for intelligent retrieval.

## Features

- **AI Chat Interface**: Natural language Q&A about Irish agriculture, farming practices, and food development
- **Knowledge Graph**: Uses Graphiti with FalkorDB to store and retrieve Teagasc knowledge (with full vector search support)
- **Research Paper Integration**: Automatically fetches and ingests open-access Teagasc research papers from OpenAlex
- **Website Crawling**: Searches teagasc.ie using Tavily API to extract website content
- **Rate Limiting**: IP-based rate limiting to prevent abuse (20 requests/minute by default)
- **Admin Dashboard**: Monitor database stats, manage ingested content, and trigger data updates

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Frontend (Next.js)                        │
│  ┌──────────────────┐        ┌──────────────────────────────┐  │
│  │   Chat Interface │        │      Admin Dashboard          │  │
│  └────────┬─────────┘        └──────────────┬───────────────┘  │
└───────────┼──────────────────────────────────┼──────────────────┘
            │                                  │
            ▼                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Backend (FastAPI)                           │
│  ┌────────────┐  ┌─────────────┐  ┌──────────────────────────┐ │
│  │ Rate Limit │  │ RAG Service │  │    Ingestion Service     │ │
│  │ Middleware │  │   (OpenAI)  │  │ (OpenAlex + Tavily)      │ │
│  └────────────┘  └──────┬──────┘  └──────────────────────────┘ │
└─────────────────────────┼───────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────────┐
│                   Graphiti Knowledge Graph                       │
│                   (FalkorDB - Vector Enabled)                    │
└─────────────────────────────────────────────────────────────────┘
```

## Prerequisites

- Python 3.11+
- Node.js 18+
- Docker & Docker Compose
- API Keys:
  - OpenAI API key
  - Tavily API key (for website crawling)

## Quick Start

### 1. Clone and Setup

```bash
# Clone the repository
cd TeagAsk

# Create backend environment file (see step 2 for contents)
```

### 2. Configure Environment Variables

Create `backend/.env`:

```env
OPENAI_API_KEY=sk-your-openai-api-key
FALKORDB_HOST=localhost
FALKORDB_PORT=6379
FALKORDB_DATABASE=teagask
TAVILY_API_KEY=tvly-your-tavily-api-key
RATE_LIMIT_PER_MINUTE=20
```

### 3. Start FalkorDB Database

```bash
# Start FalkorDB using Docker Compose
docker-compose up -d falkordb
```

Wait for FalkorDB to be healthy (check with `docker-compose ps`).

### 4. Start Backend

```bash
cd backend

# Create virtual environment
python -m venv venv
venv\Scripts\activate  # On Windows
# source venv/bin/activate  # On Linux/Mac

# Install dependencies
pip install -r requirements.txt

# Start the server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 5. Start Frontend

```bash
cd frontend

# Install dependencies
npm install

# Start development server
npm run dev
```

### 6. Access the Application

- **Chat Interface**: http://localhost:3000
- **Admin Dashboard**: http://localhost:3000/admin
- **API Documentation**: http://localhost:8000/docs
- **FalkorDB Browser**: http://localhost:3001 (visualize your knowledge graph)

## Data Ingestion

### Research Papers (OpenAlex)

1. Go to Admin Dashboard → Research Papers tab
2. Click "Scan for Papers" to fetch Teagasc research papers
3. Select papers to ingest
4. Click "Ingest Selected Papers"

### Website Content (Tavily)

1. Go to Admin Dashboard → Website Crawler tab
2. Configure start URL and max pages
3. Click "Start Crawl"

## Visualizing Your Knowledge Graph

Access the **FalkorDB Browser** at http://localhost:3001 to visualize and query your knowledge graph directly.

### Getting Started with FalkorDB Browser

1. **Connect to the Database**:
   - The browser automatically connects to `localhost:6379`
   - Select the `teagask` graph from the dropdown

2. **Run Queries**:
   ```cypher
   // View all episodic nodes (research papers & web pages)
   MATCH (e:Episodic) RETURN e LIMIT 25
   
   // View all entities extracted from content
   MATCH (n:Entity) RETURN n LIMIT 50
   
   // View relationships between entities
   MATCH (a:Entity)-[r:RELATES_TO]->(b:Entity) RETURN a, r, b LIMIT 100
   
   // Find episodes about a specific topic
   MATCH (e:Episodic) 
   WHERE e.name CONTAINS 'dairy' 
   RETURN e
   
   // View the graph schema
   CALL db.schema()
   ```

3. **Features**:
   - **Interactive Graph Visualization**: Drag, zoom, and explore nodes and relationships
   - **Query History**: Access your recent queries
   - **Node Customization**: Customize colors and styles per label
   - **Property Inspector**: Click nodes to view all properties
   - **Schema Browser**: Explore the graph structure

For more information, see the [FalkorDB Browser documentation](https://github.com/FalkorDB/falkordb-browser).

## API Endpoints

### Chat
- `POST /api/chat/` - Send a message and get AI response
- `GET /api/chat/rate-limit-status` - Check rate limit status

### Admin
- `GET /api/admin/stats` - Get database statistics
- `GET /api/admin/episodes` - List ingested episodes
- `DELETE /api/admin/episodes/{uuid}` - Delete an episode
- `GET /api/admin/graph-data` - Get graph visualization data

### Ingestion
- `GET /api/ingest/openalex/scan` - Scan for research papers
- `POST /api/ingest/openalex/ingest` - Ingest selected papers
- `POST /api/ingest/tavily/crawl` - Start website crawl
- `GET /api/ingest/status/{task_id}` - Get ingestion task status
- `GET /api/ingest/tasks` - List all ingestion tasks

## Rate Limiting

The API implements IP-based rate limiting:
- Default: 20 requests per minute per IP
- Returns HTTP 429 when limit exceeded
- Configurable via `RATE_LIMIT_PER_MINUTE` environment variable

## Development

### Backend Development

```bash
cd backend
uvicorn main:app --reload
```

### Frontend Development

```bash
cd frontend
npm run dev
```

### Running with Docker

```bash
# Build and run all services
docker-compose up -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down
```

### On-Prem Docker Prototype

#### 1. Configure environment files

Create `backend/.env`:

```env
OPENAI_API_KEY=sk-your-openai-api-key
FALKORDB_HOST=falkordb
FALKORDB_PORT=6379
FALKORDB_DATABASE=research_papers
TAVILY_API_KEY=tvly-your-tavily-api-key
RATE_LIMIT_PER_MINUTE=20
FRONTEND_URL=http://your-onprem-host:3000
```

Create `backend-admin/.env`:

```env
OPENAI_API_KEY=sk-your-openai-api-key
FALKORDB_HOST=falkordb
FALKORDB_PORT=6379
FALKORDB_DATABASE=research_papers
TAVILY_API_KEY=tvly-your-tavily-api-key
REDIS_URL=redis://falkordb:6379
# Azure AD (if admin auth is required)
AZURE_AD_TENANT_ID=
AZURE_AD_CLIENT_ID=
```

#### 2. Start the stack

```bash
docker compose up -d
```

#### 3. Access the services

- **Frontend**: http://your-onprem-host:3000
- **Public API**: http://your-onprem-host:8000/docs
- **Admin API**: http://your-onprem-host:8001/docs
- **FalkorDB Browser**: http://your-onprem-host:3001

#### 4. One-time full OpenAlex ingestion

Run from the server:

```bash
docker compose run --rm backend python scripts/full_openalex_load.py --delay-seconds 2
```

## Tech Stack

- **Frontend**: Next.js 14, React, TailwindCSS, Framer Motion
- **Backend**: Python, FastAPI, Pydantic
- **Knowledge Graph**: Graphiti, FalkorDB (open source, vector-enabled)
- **AI/LLM**: OpenAI GPT-4
- **Data Sources**: OpenAlex API, Tavily Search API
- **Rate Limiting**: slowapi

## Project Structure

```
TeagAsk/
├── frontend/                 # Next.js application
│   ├── app/
│   │   ├── page.tsx         # Chat interface
│   │   ├── admin/           # Admin dashboard
│   │   ├── globals.css      # Global styles
│   │   └── layout.tsx       # Root layout
│   └── lib/
│       └── utils.ts         # Utility functions
├── backend/                  # FastAPI application
│   ├── main.py              # App entry point
│   ├── config.py            # Configuration
│   ├── routers/
│   │   ├── chat.py          # Chat endpoints
│   │   ├── admin.py         # Admin endpoints
│   │   └── ingest.py        # Ingestion endpoints
│   ├── services/
│   │   ├── graphiti_service.py
│   │   ├── openai_service.py
│   │   ├── openalex_service.py
│   │   └── tavily_service.py
│   └── middleware/
│       └── rate_limiter.py
├── docker-compose.yml
└── README.md
```

## License

This project is for educational and research purposes. Teagasc content is subject to Teagasc's terms of use.

## Links

- [Teagasc Website](https://www.teagasc.ie)
- [OpenAlex API](https://openalex.org)
- [Graphiti Documentation](https://help.getzep.com/graphiti)
- [Tavily API](https://tavily.com)
