# Paper Ingestion Guide for TeagAsk

## Overview

TeagAsk successfully ingests research papers from OpenAlex into your FalkorDB knowledge graph using Graphiti. The system extracts entities, relationships, and creates a queryable knowledge base.

## Current Status

✅ **OpenAlex API**: Working - 4,198 Teagasc papers available
✅ **Paper Scanning**: Working - Frontend can fetch and display papers  
✅ **Paper Ingestion**: Working - Papers are being added to the knowledge graph
✅ **FalkorDB**: Working - Database stores entities and relationships
✅ **Graphiti Processing**: Working - Entities and relationships are extracted

## How to Ingest Papers

### Method 1: Via Admin Dashboard (Recommended)

1. Open http://localhost:3000/admin
2. Go to the **Research Papers** tab
3. Click **"Scan for Papers"** 
4. Select papers you want to ingest (checkboxes)
5. Click **"Ingest Selected Papers"**
6. Monitor the progress in the Tasks section

### Method 2: Via API

```bash
# Scan for papers
curl http://localhost:8000/api/ingest/openalex/scan?page=1&per_page=25

# Ingest specific papers
curl -X POST http://localhost:8000/api/ingest/openalex/ingest \
  -H "Content-Type: application/json" \
  -d '{"paper_ids": ["W2012331775"]}'
```

### Method 3: Full OpenAlex Seed Script (All Papers)

Run once to ingest **all** Teagasc papers with abstracts using the existing flow:

```bash
docker compose run --rm backend python scripts/full_openalex_load.py --delay-seconds 2
```

You can increase or decrease the delay to reduce rate limiting:

```bash
docker compose run --rm backend python scripts/full_openalex_load.py --delay-seconds 5
```

## Ingestion Process

Each paper goes through these steps:

1. **Fetch from OpenAlex** - Get paper metadata, abstract, and authors
2. **Prepare Content** - Combine title, authors, abstract into episode content
3. **Send to Graphiti** - Graphiti processes the content with GPT-4
4. **Entity Extraction** - Graphiti identifies entities (people, concepts, places)
5. **Relationship Building** - Graphiti creates relationships between entities
6. **Store in FalkorDB** - All data is persisted to the graph database

### Processing Time

- **Per Paper**: 30-60 seconds (Graphiti uses OpenAI GPT-4 for entity extraction)
- **10 Papers**: ~5-10 minutes
- **Progress Updates**: Available via `/api/ingest/status/{task_id}`

## Important Notes

### PDF Extraction is Disabled

To improve performance, PDF text extraction is currently **disabled**. The system ingests:
- ✅ Paper title
- ✅ Authors and institutions
- ✅ Abstract
- ❌ Full PDF text (disabled for speed)

To enable PDF extraction (warning: very slow):
1. Edit `backend/services/openalex_service.py`
2. Uncomment the PDF extraction code in `fetch_paper_details()`
3. Expect 5-10 minutes per paper for PDF download and text extraction

### Connection Warnings

During ingestion, you may see warnings like:
```
Error executing FalkorDB query: Connection closed by server.
LLM returned invalid duplicate_facts idx values...
```

**These are normal!** Graphiti makes many queries during entity extraction and some connections timeout. The ingestion still completes successfully.

### Windows Console Encoding

If you see `UnicodeEncodeError` in logs, this is due to Windows console not supporting emoji characters. The functionality works correctly - it's just a logging issue.

## Verification

### Check Database Stats

```bash
curl http://localhost:8000/api/admin/stats
```

Expected response:
```json
{
  "total_episodes": 6,
  "total_nodes": 262,
  "total_edges": 1009,
  "research_papers": 6,
  "website_pages": 0
}
```

### View in FalkorDB Browser

1. Open http://localhost:3001
2. Select the `teagask` graph
3. Run queries:

```cypher
// View all episodes
MATCH (e:Episodic) RETURN e LIMIT 10

// View entities
MATCH (n:Entity) RETURN n.name LIMIT 20

// View relationships
MATCH (a:Entity)-[r:RELATES_TO]->(b:Entity) 
RETURN a.name, r.name, b.name LIMIT 50
```

### List Episodes via API

```bash
curl http://localhost:8000/api/admin/episodes?limit=10
```

## Troubleshooting

### Papers Not Showing Up

1. **Check Backend Logs**: Look for ingestion progress messages
2. **Check Task Status**: `curl http://localhost:8000/api/ingest/tasks`
3. **Verify Database**: Run the stats endpoint to see counts
4. **Check FalkorDB**: Use browser at http://localhost:3001

### Ingestion Seems Stuck

- **This is normal!** Each paper takes 30-60 seconds
- Graphiti makes many AI calls to extract entities
- Check task status endpoint for progress updates
- Look for `[INGEST] [OK] Episode added successfully!` in backend logs

### Frontend Not Displaying Papers

1. Refresh the admin page
2. Check browser console for errors
3. Verify backend is running: `curl http://localhost:8000/api/admin/stats`
4. Check that papers were scanned: Click "Scan for Papers" button

## Performance Tips

1. **Ingest in Small Batches**: 5-10 papers at a time
2. **Monitor Progress**: Use the tasks API endpoint
3. **Be Patient**: Entity extraction is compute-intensive
4. **Use Filters**: Scan with specific criteria to get most relevant papers

## API Endpoints

- `GET /api/ingest/openalex/scan` - Scan for papers
- `POST /api/ingest/openalex/ingest` - Start ingestion
- `GET /api/ingest/status/{task_id}` - Check task status  
- `GET /api/ingest/tasks` - List all tasks
- `GET /api/admin/stats` - Database statistics
- `GET /api/admin/episodes` - List ingested episodes

## Known Issues & Solutions

| Issue | Solution |
|-------|----------|
| Emoji encoding errors in logs | Normal on Windows - doesn't affect functionality |
| Connection closed warnings | Normal - Graphiti makes many queries |
| Slow ingestion | Expected - AI processing takes time |
| PDF extraction timeout | PDF extraction is disabled by default |

## Next Steps

1. **Ingest More Papers**: Use the admin dashboard
2. **Visualize the Graph**: Open FalkorDB Browser
3. **Ask Questions**: Use the chat interface at http://localhost:3000
4. **Add Website Content**: Use the Tavily crawler in admin dashboard

---

**Summary**: The ingestion system is working correctly! Papers are being processed, entities extracted, and relationships built. The process is slow because it uses AI for entity extraction, but it creates a rich, queryable knowledge graph.
