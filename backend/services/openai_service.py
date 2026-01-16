import uuid
import json
from openai import AsyncOpenAI
from typing import Optional, List

from config import get_settings

settings = get_settings()


class OpenAIService:
    """Service for OpenAI API interactions."""
    
    def __init__(self):
        self.client = AsyncOpenAI(api_key=settings.openai_api_key)
        self.model = "gpt-4-turbo-preview"
        self.embedding_model = "text-embedding-3-small"
    
    async def generate_response(
        self,
        query: str,
        context: list[dict],
        conversation_id: Optional[str] = None
    ) -> dict:
        """
        Generate a response using OpenAI with RAG context.
        
        Args:
            query: User's question
            context: Retrieved context from knowledge graph
            conversation_id: Optional conversation ID for tracking
            
        Returns:
            Response with citations
        """
        if not conversation_id:
            conversation_id = str(uuid.uuid4())
        
        # Build context string from retrieved results
        context_parts = []
        citations = []
        
        for i, item in enumerate(context):
            context_parts.append(f"[Source {i+1}]: {item.get('content', '')}")
            
            # Build citation
            source_type = item.get('source_type', 'unknown')
            if 'research' in source_type.lower() or 'paper' in source_type.lower():
                source_type = "research_paper"
            elif 'website' in source_type.lower():
                source_type = "website"
            else:
                source_type = "knowledge_base"
            
            citations.append({
                "title": item.get('name', f'Source {i+1}'),
                "source_type": source_type,
                "url": item.get('url'),
                "snippet": item.get('content', '')[:300] + "..." if len(item.get('content', '')) > 300 else item.get('content', '')
            })
        
        context_text = "\n\n".join(context_parts) if context_parts else "No specific context available."
        
        # System prompt for agricultural expertise
        system_prompt = """You are TeagAsk, an AI assistant specializing in Irish agriculture and food development. 
You have access to Teagasc's research papers and website content.

Your role is to:
1. Provide accurate, helpful information about farming, agriculture, food production, and rural development in Ireland
2. Base your answers on the provided context from Teagasc's knowledge base
3. Be practical and actionable in your advice
4. Acknowledge when you don't have enough information to answer confidently
5. Recommend consulting with Teagasc advisors for complex or critical decisions

When answering:
- Reference specific sources when possible (e.g., "According to Teagasc research...")
- Use clear, accessible language suitable for farmers and the general public
- Include relevant details like timing, quantities, or conditions when applicable
- Be mindful of Irish climate, regulations, and farming practices

If the question is outside your knowledge base or requires professional judgment, suggest contacting Teagasc directly."""

        # Build the prompt with context
        user_prompt = f"""Context from Teagasc Knowledge Base:
{context_text}

User Question: {query}

Please provide a helpful, accurate response based on the context above. If the context doesn't contain relevant information, acknowledge this and provide general guidance while recommending the user consult Teagasc directly for specific advice."""

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.7,
                max_tokens=1500
            )
            
            response_text = response.choices[0].message.content
            
            # Filter citations to only include relevant ones (those referenced in context)
            relevant_citations = citations[:5] if citations else []
            
            return {
                "response": response_text,
                "citations": relevant_citations,
                "conversation_id": conversation_id
            }
            
        except Exception as e:
            raise RuntimeError(f"OpenAI API error: {str(e)}")
    
    async def extract_topics(
        self,
        content: str,
        title: str = "",
        max_topics: int = 5
    ) -> List[dict]:
        """
        Extract research topics from web content using GPT-4.
        
        This is used to identify topics from Tavily-scraped web pages
        that can then be matched to OpenAlex topics.
        
        Args:
            content: The text content to analyze
            title: Optional title for context
            max_topics: Maximum number of topics to extract
            
        Returns:
            List of extracted topic dicts with name and confidence
        """
        # Truncate content to avoid token limits
        max_content_length = 8000
        if len(content) > max_content_length:
            content = content[:max_content_length] + "..."
        
        system_prompt = """You are a research topic extraction expert. Your task is to identify 
the main research topics from the given content. Focus on academic/scientific topics that would 
appear in research databases like OpenAlex.

Output topics in JSON format. Each topic should be:
- A specific research area (not too broad, not too narrow)
- Suitable for categorizing academic research
- Similar to topics found in academic databases

Example output:
[
    {"name": "Gut Microbiome", "confidence": 0.95, "keywords": ["microbiota", "intestinal bacteria"]},
    {"name": "Food Fermentation", "confidence": 0.85, "keywords": ["fermented foods", "probiotics"]}
]"""

        user_prompt = f"""Extract the main research topics from this content.

Title: {title}

Content:
{content}

Extract up to {max_topics} topics. Return ONLY valid JSON array, no other text."""

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.3,
                max_tokens=500,
                response_format={"type": "json_object"}
            )
            
            result_text = response.choices[0].message.content
            
            # Parse JSON response
            try:
                # Handle both array and object responses
                parsed = json.loads(result_text)
                if isinstance(parsed, dict):
                    # If wrapped in an object, try to find the array
                    topics = parsed.get("topics", parsed.get("results", []))
                else:
                    topics = parsed
                
                # Normalize topic format
                normalized_topics = []
                for topic in topics[:max_topics]:
                    if isinstance(topic, str):
                        normalized_topics.append({
                            "name": topic,
                            "confidence": 0.8,
                            "keywords": []
                        })
                    elif isinstance(topic, dict):
                        normalized_topics.append({
                            "name": topic.get("name", topic.get("topic", "")),
                            "confidence": topic.get("confidence", 0.8),
                            "keywords": topic.get("keywords", [])
                        })
                
                return normalized_topics
                
            except json.JSONDecodeError:
                print(f"Failed to parse topic extraction JSON: {result_text}")
                return []
                
        except Exception as e:
            print(f"Topic extraction error: {e}")
            return []
    
    async def get_embedding(self, text: str) -> List[float]:
        """
        Get embedding vector for a text string.
        
        Used for semantic similarity matching between extracted topics
        and OpenAlex topics.
        
        Args:
            text: Text to embed
            
        Returns:
            Embedding vector as list of floats
        """
        try:
            response = await self.client.embeddings.create(
                model=self.embedding_model,
                input=text
            )
            return response.data[0].embedding
        except Exception as e:
            print(f"Embedding error: {e}")
            return []
    
    async def match_topics_to_openalex(
        self,
        extracted_topics: List[dict],
        openalex_topics: List[dict],
        threshold: float = 0.5
    ) -> List[dict]:
        """
        Match extracted topics to OpenAlex topics using semantic similarity.
        
        This compares extracted topic names to OpenAlex topic names and keywords
        using embeddings to find the best matches.
        
        Args:
            extracted_topics: Topics extracted via extract_topics()
            openalex_topics: Candidate OpenAlex topics from search
            threshold: Minimum similarity score to consider a match
            
        Returns:
            List of matched topic pairs with scores
        """
        if not extracted_topics or not openalex_topics:
            return []
        
        matches = []
        
        for extracted in extracted_topics:
            extracted_name = extracted.get("name", "")
            if not extracted_name:
                continue
            
            # Get embedding for extracted topic
            extracted_embedding = await self.get_embedding(extracted_name)
            if not extracted_embedding:
                continue
            
            best_match = None
            best_score = 0.0
            
            for oa_topic in openalex_topics:
                oa_name = oa_topic.get("name", "")
                if not oa_name:
                    continue
                
                # Build text to embed (name + keywords)
                oa_text = oa_name
                keywords = oa_topic.get("keywords", [])
                if keywords:
                    oa_text += " " + " ".join(keywords[:5])
                
                # Get embedding for OpenAlex topic
                oa_embedding = await self.get_embedding(oa_text)
                if not oa_embedding:
                    continue
                
                # Calculate cosine similarity
                similarity = self._cosine_similarity(extracted_embedding, oa_embedding)
                
                if similarity > best_score:
                    best_score = similarity
                    best_match = oa_topic
            
            if best_match and best_score >= threshold:
                matches.append({
                    "extracted_topic": extracted_name,
                    "extracted_confidence": extracted.get("confidence", 0.8),
                    "matched_openalex_id": best_match.get("openalex_id"),
                    "matched_openalex_name": best_match.get("name"),
                    "match_score": best_score,
                    "match_method": "embedding"
                })
        
        return matches
    
    def _cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """
        Calculate cosine similarity between two vectors.
        
        Args:
            vec1: First vector
            vec2: Second vector
            
        Returns:
            Cosine similarity score (0-1)
        """
        if not vec1 or not vec2 or len(vec1) != len(vec2):
            return 0.0
        
        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        magnitude1 = sum(a * a for a in vec1) ** 0.5
        magnitude2 = sum(b * b for b in vec2) ** 0.5
        
        if magnitude1 == 0 or magnitude2 == 0:
            return 0.0
        
        return dot_product / (magnitude1 * magnitude2)