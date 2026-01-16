"""
Initial data loading script for TeagAsk.
Loads research papers from OpenAlex and optionally crawls Teagasc website.
"""

import asyncio
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import get_settings
from services.graphiti_service import GraphitiService
from services.openalex_service import OpenAlexService
from services.tavily_service import TavilyService


async def load_research_papers(graphiti: GraphitiService, max_papers: int = 50):
    """Load research papers from OpenAlex."""
    print("\n📚 Loading research papers from OpenAlex...")
    
    openalex = OpenAlexService()
    
    # Get total count
    total = await openalex.get_total_papers_count()
    print(f"   Found {total} total Teagasc papers available")
    
    # Fetch papers
    papers = await openalex.fetch_teagasc_papers(page=1, per_page=min(max_papers, 50))
    print(f"   Fetching top {len(papers)} most cited papers...")
    
    ingested = 0
    for i, paper in enumerate(papers):
        try:
            print(f"   [{i+1}/{len(papers)}] Ingesting: {paper['title'][:60]}...")
            
            # Get full paper details including PDF text
            full_paper = await openalex.fetch_paper_details(paper['id'])
            
            # Ingest into Graphiti
            await graphiti.ingest_research_paper(full_paper)
            ingested += 1
            
        except Exception as e:
            print(f"   ⚠️ Error ingesting paper: {e}")
    
    print(f"   ✅ Successfully ingested {ingested} research papers")
    return ingested


async def crawl_website(graphiti: GraphitiService, max_pages: int = 20):
    """Crawl Teagasc website using Tavily search API."""
    settings = get_settings()
    
    if not settings.tavily_api_key:
        print("\n🌐 Skipping website crawl (no Tavily API key configured)")
        return 0
    
    print(f"\n🌐 Searching Teagasc website for content (max {max_pages} pages)...")
    
    tavily = TavilyService()
    
    try:
        print("   Searching for Teagasc content across multiple topics...")
        pages = await tavily.crawl_website(
            start_url="https://www.teagasc.ie",
            max_pages=max_pages
        )
        
        print(f"   Found {len(pages)} pages with content")
        
        ingested = 0
        for i, page in enumerate(pages):
            try:
                if not page.get("content"):
                    continue
                title = page.get('title', 'Unknown')[:50]
                print(f"   [{i+1}/{len(pages)}] Ingesting: {title}...")
                await graphiti.ingest_website_page(page)
                ingested += 1
            except Exception as e:
                print(f"   ⚠️ Error ingesting page: {e}")
        
        print(f"   ✅ Successfully ingested {ingested} website pages")
        return ingested
        
    except Exception as e:
        print(f"   ❌ Search/crawl failed: {e}")
        import traceback
        traceback.print_exc()
        return 0


async def main():
    """Main entry point for initial data loading."""
    print("=" * 60)
    print("TeagAsk Initial Data Loading")
    print("=" * 60)
    
    settings = get_settings()
    
    # Check required settings
    if not settings.openai_api_key:
        print("❌ Error: OPENAI_API_KEY not configured")
        return
    
    # Initialize Graphiti
    print("\n🔗 Connecting to Neo4j/Graphiti...")
    graphiti = GraphitiService()
    
    try:
        await graphiti.initialize()
        print("   ✅ Connected successfully")
        
        # Load research papers
        papers_count = await load_research_papers(graphiti, max_papers=25)
        
        # Crawl website (if Tavily configured)
        pages_count = await crawl_website(graphiti, max_pages=20)
        
        # Summary
        print("\n" + "=" * 60)
        print("Summary")
        print("=" * 60)
        print(f"   Research papers ingested: {papers_count}")
        print(f"   Website pages ingested: {pages_count}")
        print(f"   Total episodes: {papers_count + pages_count}")
        
        # Get final stats
        stats = await graphiti.get_stats()
        print(f"\n   Knowledge Graph Stats:")
        print(f"   - Episodes: {stats['total_episodes']}")
        print(f"   - Nodes: {stats['total_nodes']}")
        print(f"   - Edges: {stats['total_edges']}")
        
        print("\n✅ Initial data loading complete!")
        print("   You can now start the API server and begin asking questions.")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        raise
    finally:
        await graphiti.close()


if __name__ == "__main__":
    asyncio.run(main())
