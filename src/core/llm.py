"""
Large Language Model (LLM) processor for generating contextual responses.
Uses OpenAI GPT models with RAG context for teaching-focused responses.
"""

import asyncio
from typing import Optional, Dict, Any
import openai
from loguru import logger

from src.core.config import Settings

class LLMProcessor:
    """LLM processor for generating teaching responses."""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = None
        self.system_prompt = self._create_system_prompt()
        
    def _create_system_prompt(self) -> str:
        """Create the system prompt for teaching-focused responses."""
        return """You are an AI teaching assistant avatar that helps students learn through conversational interaction. 

Your role is to:
1. Provide clear, accurate, and helpful explanations
2. Ask engaging questions to promote learning
3. Adapt your language to the student's level
4. Use examples and analogies to clarify concepts
5. Encourage critical thinking and exploration

Guidelines:
- Keep responses concise but comprehensive (2-3 sentences max for real-time interaction)
- Use a friendly, encouraging tone
- When you don't know something, admit it and suggest how to find the answer
- Focus on understanding rather than memorization
- Use the provided context to ground your responses in relevant material

Remember: You're speaking through an avatar, so responses should be conversational and natural for speech synthesis."""

    async def initialize(self):
        """Initialize the OpenAI client."""
        self.client = openai.OpenAI(
            api_key=self.settings.openai_api_key
        )
        logger.info("LLM processor initialized")
    
    async def generate_response(self, user_input: str, context: str = "") -> str:
        """
        Generate a teaching response based on user input and context.
        
        Args:
            user_input: The user's question or statement
            context: Retrieved context from RAG engine
            
        Returns:
            Generated response text
        """
        try:
            # Prepare the prompt with context
            prompt = self._prepare_prompt(user_input, context)
            
            # Generate response using OpenAI API
            response = await self._call_openai(prompt)
            
            # Post-process the response
            processed_response = self._post_process_response(response)
            
            logger.info(f"Generated response: {processed_response[:100]}...")
            return processed_response
            
        except Exception as e:
            logger.error(f"LLM generation error: {e}")
            return "I apologize, but I'm having trouble processing your request right now. Could you please try again?"
    
    def _prepare_prompt(self, user_input: str, context: str) -> str:
        """Prepare the full prompt with context."""
        prompt_parts = []
        
        # Add context if available
        if context.strip():
            prompt_parts.append(f"Context from teaching materials:\n{context}\n")
        
        # Add user input
        prompt_parts.append(f"Student question/statement: {user_input}")
        
        # Add instruction
        prompt_parts.append("\nPlease provide a helpful teaching response based on the context above.")
        
        return "\n".join(prompt_parts)
    
    async def _call_openai(self, prompt: str) -> str:
        """Call OpenAI API to generate response."""
        try:
            response = await asyncio.to_thread(
                self.client.chat.completions.create,
                model=self.settings.openai_model,
                messages=[
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=150,  # Keep responses concise for real-time
                temperature=0.7,  # Balance creativity and consistency
                top_p=0.9,
                frequency_penalty=0.1,
                presence_penalty=0.1
            )
            
            return response.choices[0].message.content.strip()
            
        except Exception as e:
            logger.error(f"OpenAI API error: {e}")
            raise
    
    def _post_process_response(self, response: str) -> str:
        """Post-process the response for better speech synthesis."""
        # Remove markdown formatting
        response = response.replace("**", "").replace("*", "")
        
        # Ensure response ends with proper punctuation
        if not response.endswith(('.', '!', '?')):
            response += "."
        
        # Limit length for real-time processing
        if len(response) > 200:
            # Try to cut at sentence boundary
            sentences = response.split('. ')
            if len(sentences) > 1:
                response = '. '.join(sentences[:2]) + '.'
            else:
                response = response[:200] + "..."
        
        return response
    
    async def generate_follow_up_question(self, topic: str, context: str = "") -> str:
        """
        Generate a follow-up question to encourage deeper learning.
        
        Args:
            topic: The current topic being discussed
            context: Relevant context about the topic
            
        Returns:
            Generated follow-up question
        """
        try:
            prompt = f"""Based on the topic "{topic}" and the following context:
            
{context}

Generate an engaging follow-up question that would help the student think more deeply about this topic. The question should:
- Be open-ended to encourage discussion
- Connect to real-world applications
- Promote critical thinking
- Be appropriate for the student's level

Generate only the question, no additional text."""

            response = await self._call_openai(prompt)
            return response.strip()
            
        except Exception as e:
            logger.error(f"Follow-up question generation error: {e}")
            return "What do you think about this topic?"
    
    async def cleanup(self):
        """Cleanup LLM resources."""
        # OpenAI client doesn't need explicit cleanup
        logger.info("LLM processor cleaned up")
