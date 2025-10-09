"""
Retrieval-Augmented Generation (RAG) engine for knowledge retrieval.
Uses vector embeddings and semantic search to find relevant teaching content.
"""

import asyncio
from typing import List, Dict, Any, Optional
import chromadb
from chromadb.config import Settings as ChromaSettings
from sentence_transformers import SentenceTransformer
import openai
from loguru import logger

from src.core.config import Settings

class RAGEngine:
    """RAG engine for retrieving relevant teaching content."""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.chroma_client = None
        self.collection = None
        self.embedding_model = None
        self.openai_client = None
        
    async def initialize(self):
        """Initialize RAG components."""
        logger.info("Initializing RAG engine...")
        
        # Initialize ChromaDB
        self.chroma_client = chromadb.PersistentClient(
            path=self.settings.chroma_persist_directory
        )
        
        # Get or create collection
        self.collection = self.chroma_client.get_or_create_collection(
            name="teaching_knowledge",
            metadata={"description": "Teaching content for avatar responses"}
        )
        
        # Initialize embedding model
        self.embedding_model = SentenceTransformer('all-MiniLM-L6-v2')
        
        # Initialize OpenAI client
        self.openai_client = openai.OpenAI(
            api_key=self.settings.openai_api_key
        )
        
        logger.info("RAG engine initialized successfully")
    
    async def retrieve_context(self, query: str, top_k: int = 5) -> str:
        """
        Retrieve relevant context for the given query.
        
        Args:
            query: User's question or input
            top_k: Number of relevant documents to retrieve
            
        Returns:
            Retrieved context as formatted string
        """
        try:
            # Generate query embedding
            query_embedding = self.embedding_model.encode([query])
            
            # Search for similar documents
            results = self.collection.query(
                query_embeddings=query_embedding.tolist(),
                n_results=top_k,
                include=["documents", "metadatas", "distances"]
            )
            
            # Format retrieved context
            context_parts = []
            if results["documents"] and results["documents"][0]:
                for i, doc in enumerate(results["documents"][0]):
                    metadata = results["metadatas"][0][i] if results["metadatas"] else {}
                    distance = results["distances"][0][i] if results["distances"] else 0
                    
                    # Only include documents with reasonable similarity
                    if distance < 0.8:  # Adjust threshold as needed
                        source = metadata.get("source", "Unknown")
                        context_parts.append(f"[Source: {source}]\n{doc}")
            
            context = "\n\n".join(context_parts)
            logger.info(f"Retrieved {len(context_parts)} relevant documents")
            
            return context
            
        except Exception as e:
            logger.error(f"RAG retrieval error: {e}")
            return ""
    
    async def add_document(self, text: str, metadata: Dict[str, Any], doc_id: str = None):
        """
        Add a document to the knowledge base.
        
        Args:
            text: Document content
            metadata: Document metadata (source, type, etc.)
            doc_id: Optional document ID
        """
        try:
            # Generate embedding for the document
            embedding = self.embedding_model.encode([text])
            
            # Add to collection
            self.collection.add(
                embeddings=embedding.tolist(),
                documents=[text],
                metadatas=[metadata],
                ids=[doc_id] if doc_id else None
            )
            
            logger.info(f"Added document to knowledge base: {metadata.get('source', 'Unknown')}")
            
        except Exception as e:
            logger.error(f"Error adding document: {e}")
    
    async def add_documents_batch(self, documents: List[Dict[str, Any]]):
        """
        Add multiple documents to the knowledge base.
        
        Args:
            documents: List of dicts with 'text', 'metadata', and optional 'id' keys
        """
        try:
            texts = [doc["text"] for doc in documents]
            metadatas = [doc["metadata"] for doc in documents]
            ids = [doc.get("id") for doc in documents]
            
            # Generate embeddings
            embeddings = self.embedding_model.encode(texts)
            
            # Add to collection
            self.collection.add(
                embeddings=embeddings.tolist(),
                documents=texts,
                metadatas=metadatas,
                ids=ids
            )
            
            logger.info(f"Added {len(documents)} documents to knowledge base")
            
        except Exception as e:
            logger.error(f"Error adding documents batch: {e}")
    
    async def search_similar(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        """
        Search for similar documents with detailed results.
        
        Args:
            query: Search query
            top_k: Number of results to return
            
        Returns:
            List of similar documents with metadata
        """
        try:
            query_embedding = self.embedding_model.encode([query])
            
            results = self.collection.query(
                query_embeddings=query_embedding.tolist(),
                n_results=top_k,
                include=["documents", "metadatas", "distances"]
            )
            
            similar_docs = []
            if results["documents"] and results["documents"][0]:
                for i, doc in enumerate(results["documents"][0]):
                    metadata = results["metadatas"][0][i] if results["metadatas"] else {}
                    distance = results["distances"][0][i] if results["distances"] else 0
                    
                    similar_docs.append({
                        "text": doc,
                        "metadata": metadata,
                        "similarity": 1 - distance,  # Convert distance to similarity
                        "distance": distance
                    })
            
            return similar_docs
            
        except Exception as e:
            logger.error(f"Similarity search error: {e}")
            return []
    
    async def cleanup(self):
        """Cleanup RAG resources."""
        if self.chroma_client:
            # ChromaDB handles its own cleanup
            pass
        logger.info("RAG engine cleaned up")
