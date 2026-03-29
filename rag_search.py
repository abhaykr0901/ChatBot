import json
import logging
import re
import urllib.parse
import urllib.request

try:
    from duckduckgo_search import DDGS
    HAS_DDGS = True
except ImportError:
    HAS_DDGS = False

def clean_html(raw_html: str) -> str:
    cleanr = re.compile('<.*?>')
    return re.sub(cleanr, '', raw_html).strip()

def search_wikipedia(query: str) -> str:
    q = urllib.parse.quote(query)
    url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&utf8=&format=json"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode('utf-8'))
            results = data.get('query', {}).get('search', [])
            snippets = []
            for r in results[:4]:
                title = r.get('title', '')
                snippet = clean_html(r.get('snippet', ''))
                if "may refer to" not in snippet.lower():
                    snippets.append(f"Wikipedia [{title}]: {snippet}")
            return "\n".join(snippets)
    except Exception as e:
        logging.warning(f"Wikipedia search failed: {e}")
        return ""

def search_ddg_fallback(query: str) -> str:
    try:
        url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
        req = urllib.request.Request(
            url, 
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            html = response.read().decode('utf-8')
            snippets = re.findall(r'<a class="result__snippet[^>]*>(.*?)</a>', html, flags=re.IGNORECASE | re.DOTALL)
            results = []
            for s in snippets[:3]:
                clean = re.sub(r'<[^>]+>', '', s).strip()
                if clean:
                    results.append(clean)
            return "\n".join(f"- {res}" for res in results)
    except Exception as e:
        logging.warning(f"DDG fallback search failed: {e}")
        return ""

def get_web_context(query: str) -> str:
    """
    RAG Web Search:
    Fetches context from DuckDuckGo or Wikipedia about the given query.
    Used for answering questions about colleges other than IIT Delhi.
    """
    context_parts = []
    
    # Try DuckDuckGo Search Library
    if HAS_DDGS:
        try:
            results = DDGS().text(query + " college admission fees placements", max_results=3)
            ddg_text = "\n".join([f"- {r.get('title', '')}: {r.get('body', '')}" for r in results])
            if ddg_text.strip():
                context_parts.append(f"Web Search Results:\n{ddg_text}")
        except Exception as e:
            logging.warning(f"DDGS library search failed: {e}")
            
    # If DDGS library fails or is not installed, try raw HTML DDG wrapper
    if not context_parts:
        fb_ddg = search_ddg_fallback(query + " college admission fees")
        if fb_ddg:
             context_parts.append(f"Web Search Results:\n{fb_ddg}")
    
    # Always append Wikipedia for solid background info
    wiki_info = search_wikipedia(query)
    if wiki_info:
        context_parts.append(f"Encyclopedia Information:\n{wiki_info}")
        
    merged = "\n\n".join(context_parts)
    if not merged.strip():
        merged = "No specific online information could be retrieved."
        
    return merged
