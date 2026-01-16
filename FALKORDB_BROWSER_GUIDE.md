# FalkorDB Browser Usage Guide for TeagAsk

## Overview

The FalkorDB Browser provides a powerful visualization and query interface for your TeagAsk knowledge graph. Access it at **http://localhost:3001** when your Docker container is running.

## Quick Start

1. **Start the Database**:
   ```bash
   docker compose up -d falkordb
   ```

2. **Open the Browser**:
   - Navigate to http://localhost:3001
   - The connection to `localhost:6379` is automatic
   - Select the `teagask` graph

## Understanding Your Knowledge Graph Structure

### Node Types

1. **Episodic Nodes** (`Episodic`):
   - Represent research papers and web pages that have been ingested
   - Properties: `uuid`, `name`, `content`, `source_description`, `created_at`

2. **Entity Nodes** (`Entity`):
   - Extracted entities from your content (people, places, concepts, etc.)
   - Properties: `uuid`, `name`, `summary`, embeddings for vector search

3. **Community Nodes**:
   - Groups of related entities
   - Automatically created by Graphiti

### Relationship Types

- **RELATES_TO**: Connects entities that are semantically related
- **MENTIONS**: Connects episodes to entities mentioned within them

## Useful Queries

### Explore Your Data

```cypher
// Count all nodes by type
MATCH (n) RETURN labels(n) as type, count(n) as count

// View recent episodes
MATCH (e:Episodic) 
RETURN e.name, e.source_description, e.created_at 
ORDER BY e.created_at DESC 
LIMIT 10

// Find all research papers
MATCH (e:Episodic) 
WHERE e.source_description CONTAINS 'Research Paper'
RETURN e.name, e.created_at
LIMIT 20

// Find all website pages
MATCH (e:Episodic) 
WHERE e.source_description CONTAINS 'Website'
RETURN e.name, e.created_at
LIMIT 20
```

### Entity Exploration

```cypher
// Most connected entities
MATCH (e:Entity)-[r]-()
RETURN e.name, count(r) as connections
ORDER BY connections DESC
LIMIT 20

// Find entities and their relationships
MATCH (a:Entity)-[r:RELATES_TO]->(b:Entity)
RETURN a.name, type(r), b.name
LIMIT 50

// Explore an entity's neighborhood
MATCH (e:Entity {name: 'dairy farming'})-[r]-(related)
RETURN e, r, related
LIMIT 25
```

### Search for Specific Topics

```cypher
// Find episodes about dairy
MATCH (e:Episodic)
WHERE e.name CONTAINS 'dairy' OR e.content CONTAINS 'dairy'
RETURN e.name, e.source_description
LIMIT 10

// Find entities about sustainability
MATCH (e:Entity)
WHERE e.name CONTAINS 'sustainab' OR e.summary CONTAINS 'sustainab'
RETURN e.name, e.summary
LIMIT 10
```

### Graph Structure Analysis

```cypher
// View the schema
CALL db.schema()

// Count nodes and relationships
MATCH (n)
WITH count(n) as nodeCount
MATCH ()-[r]->()
RETURN nodeCount, count(r) as relationshipCount

// Find disconnected episodes
MATCH (e:Episodic)
WHERE NOT (e)-[]->()
RETURN e.name, e.created_at
```

### Advanced: Path Finding

```cypher
// Find paths between two entities
MATCH path = (a:Entity {name: 'dairy'})-[*1..3]-(b:Entity {name: 'climate'})
RETURN path
LIMIT 5

// Find the shortest path
MATCH (start:Entity), (end:Entity)
WHERE start.name CONTAINS 'milk' AND end.name CONTAINS 'export'
MATCH path = shortestPath((start)-[*]-(end))
RETURN path
LIMIT 1
```

## Browser Features

### 1. Graph Visualization
- **Zoom**: Mouse wheel or pinch gesture
- **Pan**: Click and drag on empty space
- **Select**: Click on nodes or edges
- **Multi-select**: Hold Ctrl/Cmd and click

### 2. Node Customization
- Click the "Style" button in the toolbar
- Choose colors for different node labels
- Set which property to display as the node caption
- Adjust node sizes

### 3. Query History
- Access your recent queries from the history panel
- Click to re-run any previous query
- Export query results to JSON

### 4. Property Inspector
- Click any node to view all its properties
- Edit properties inline (if permissions allow)
- Copy property values

### 5. Search
- Use the search bar to find specific nodes
- Search by node name, label, or property
- Results are ranked by relevance

## Tips for TeagAsk

1. **After Ingesting Papers**: Run this query to see what was added:
   ```cypher
   MATCH (e:Episodic)
   WHERE e.created_at > datetime() - duration({days: 1})
   RETURN e.name, e.created_at
   ```

2. **Find Highly Relevant Content**: Look for entities with many connections:
   ```cypher
   MATCH (e:Entity)-[r]-()
   WITH e, count(r) as connections
   WHERE connections > 5
   RETURN e.name, connections
   ORDER BY connections DESC
   ```

3. **Visualize Topic Clusters**: Use the community structure:
   ```cypher
   MATCH (c:Community)-[]-(e:Entity)
   RETURN c, e
   LIMIT 100
   ```

4. **Debug Empty Searches**: If the chat returns no results, check if data exists:
   ```cypher
   MATCH (n) RETURN count(n) as total_nodes
   ```

## Troubleshooting

### Browser Won't Load
```bash
# Check if container is running
docker ps | grep falkordb

# Check logs
docker logs teagask-falkordb

# Restart container
docker compose restart falkordb
```

### No Data Visible
```cypher
// Check if the teagask graph exists
CALL db.labels()

// Check if nodes exist
MATCH (n) RETURN count(n)
```

### Connection Issues
- Ensure FalkorDB is running on port 6379
- Check firewall settings
- Verify the graph name is `teagask`

## Resources

- [FalkorDB Documentation](https://docs.falkordb.com/)
- [FalkorDB Browser GitHub](https://github.com/FalkorDB/falkordb-browser)
- [Cypher Query Language](https://neo4j.com/docs/cypher-manual/current/)
- [Graphiti Documentation](https://help.getzep.com/graphiti)

## Note

The FalkorDB Browser uses Cypher query language, which is compatible with Neo4j syntax. Most Neo4j Cypher queries will work with FalkorDB.
