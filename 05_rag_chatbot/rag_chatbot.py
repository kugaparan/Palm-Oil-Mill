"""
=============================================================================
AI-POWERED PALM OIL MILL INTELLIGENCE PLATFORM
RAG Chatbot — Ask questions about plant manuals and SOPs
=============================================================================

WHAT IS RAG?
  RAG = Retrieval-Augmented Generation.
  Instead of relying only on the LLM's training knowledge, RAG:
    1. RETRIEVES relevant passages from your documents (manuals, SOPs, specs)
    2. AUGMENTS the LLM's prompt with those passages
    3. GENERATES an answer grounded in your actual documents

  This is critical for industrial AI because:
    - LLMs don't know your specific mill's procedures
    - SOPs change — you want answers from the LATEST version
    - Auditability: you can cite exactly which section was used

ARCHITECTURE:
  PDF/Word manuals
       ↓ (chunking + embedding)
  Vector Store (ChromaDB)
       ↓ (similarity search)
  Retrieved chunks
       ↓ (stuffed into prompt)
  LLM (Claude/GPT-4)
       ↓
  Grounded answer + source citations

TEACHING: Run this after placing your PDF manuals in:
  05_rag_chatbot/documents/
=============================================================================
"""

import os
import json
import sqlite3
from pathlib import Path
from datetime import datetime
from typing import Optional

# ─── Check dependencies ───────────────────────────────────────────────────────
try:
    # Suppress the langchain-community deprecation warning (it still works fine)
    import warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="langchain")

    from langchain_community.document_loaders import (
        PyPDFLoader, DirectoryLoader, TextLoader
    )
    from langchain.text_splitter import RecursiveCharacterTextSplitter
    from langchain_community.vectorstores import Chroma
    from langchain_community.embeddings import HuggingFaceEmbeddings
    from langchain.chains import RetrievalQA, ConversationalRetrievalChain
    from langchain.memory import ConversationBufferWindowMemory
    from langchain.prompts import PromptTemplate
    LANGCHAIN_OK = True
except ImportError:
    LANGCHAIN_OK = False
    print("Install: pip install langchain langchain-community chromadb pypdf sentence-transformers")

try:
    import anthropic
    ANTHROPIC_OK = True
except ImportError:
    ANTHROPIC_OK = False

try:
    from openai import OpenAI
    OPENAI_OK = True
except ImportError:
    OPENAI_OK = False

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent.parent
DOC_DIR     = Path(__file__).parent / "documents"
CHROMA_DIR  = Path(__file__).parent / "chroma_db"
DB_PATH     = BASE_DIR / "02_data_generation" / "output_data" / "palm_oil_mill.db"
DOC_DIR.mkdir(exist_ok=True)
CHROMA_DIR.mkdir(exist_ok=True)

# =============================================================================
# STEP 1: CREATE SAMPLE SOPs (simulated plant documents)
# =============================================================================

SAMPLE_SOPS = {
    "SOP_001_FFB_Reception.txt": """
STANDARD OPERATING PROCEDURE — FFB RECEPTION & GRADING
SOP No: POM-SOP-001 | Rev: 3 | Date: Jan 2024

1. PURPOSE
   To ensure consistent quality grading of Fresh Fruit Bunches (FFB)
   arriving at the mill intake yard.

2. SCOPE
   Applies to all weighbridge operators, graders, and yard supervisors.

3. FFB QUALITY GRADES (Malaysian Palm Oil Board Standard)

   RIPE (Grade A): Detached fruitlets visible on bunch surface.
   At least 5 fruitlets detached per bunch. Ideal for processing.
   Target: minimum 70% of intake.

   UNDERRIPE (Grade B): No or fewer than 5 fruitlets detached.
   High unripe fruitlet proportion. Will cause low OER.
   Action: Negotiate with estate for re-delivery after ripening.

   OVERRIPE: Fruitlets shedding excessively. FFA increases rapidly.
   Accept only if FFA < 2% on arrival. Rush to processing within 24h.

   EMPTY BUNCHES (Rotten): No mesocarp remaining. Reject at gate.

4. WEIGHING PROCEDURE
   4.1 All lorries enter via Gate 1 and proceed to Weighbridge A or B.
   4.2 Gross weight recorded before unloading. Tare after.
   4.3 Lot number assigned: [Year][Month][Day][Sequential 3-digit].
   4.4 Temperature check: bunches > 40°C may indicate spontaneous
       combustion — do not store, rush to sterilizer.

5. QUALITY SCORE CALCULATION
   Score = (Ripe% × 1.0) + (Overripe% × 0.7) + (Underripe% × 0.5) +
           (Unripe% × 0.1) + (Empty% × 0.0)
   Target Score: > 70. Reject if Score < 40.

6. OER IMPACT OF POOR QUALITY FFB
   Every 1% decrease in Ripe% → approximately 0.1% decrease in OER.
   High unripe FFB: lipase enzyme remains active → high FFA post-pressing.
   High empty bunches: dilute volume with no oil contribution.

7. ESTATE FEEDBACK
   Daily quality report sent to each estate by 5 PM.
   Repeat offenders (Score < 50 for 3 consecutive days) flagged to GM.
""",

    "SOP_002_Sterilization.txt": """
STANDARD OPERATING PROCEDURE — STERILIZATION
SOP No: POM-SOP-002 | Rev: 5 | Date: Jan 2024

1. PURPOSE
   Define the correct sterilization cycle to maximise oil extraction
   and minimise FFA formation.

2. BACKGROUND (TEACHING)
   Raw FFB contains lipase enzyme in the mesocarp. Within hours of
   cutting, lipase breaks down triglycerides into FFA + glycerol.
   High FFA = lower CPO grade = price penalty.
   Sterilization at 135-145°C deactivates lipase in 20-25 minutes.
   It also softens the fruitlet for easy stripping and loosens the nut.

3. STANDARD 3-PEAK CYCLE
   Total cycle time: 85-95 minutes.

   Phase 1 - Deaeration (0-20 min):
     Open inlet steam. Bleed air from vessel until pressure reaches 0.5 bar.
     Air pockets cause uneven sterilization (cold spots).
     Cold spots = unsterilized bunches = high FFA and poor stripping.

   Phase 2 - Peak 1 (20-40 min):
     Steam in to 1.5 bar (128°C). Hold for 10 minutes.
     Drain condensate fully before Peak 2.
     Purpose: begins softening, flushes initial condensate/sap.

   Phase 3 - Peak 2 (40-65 min):
     Steam to 2.0 bar (134°C). Hold for 10 minutes.
     Second condensate drainage.

   Phase 4 - Peak 3 (65-90 min):
     Steam to 2.8-3.0 bar (141-143°C). Hold for 20 minutes.
     Maximum temperature — completes sterilization, softens stalk.

   Phase 5 - Exhaust (90-95 min):
     Release steam. Verify pressure = 0 before opening door.

4. COMMON PROBLEMS

   LOW OER AFTER STERILIZATION:
   - Insufficient deaeration: air pockets → cold spots
   - Low Peak 3 pressure (< 2.6 bar): inadequate sterilization
   - Short holding time: bunches not fully softened
   Investigation: Check cycle chart. Measure actual peak temperatures.

   HIGH FFA FROM STERILIZER:
   - Overlong sterilization: hydrolysis proceeds even at high temp
   - Condensate not drained: sour condensate recirculates
   - Late processing after long queue: FFA already rising pre-sterilizer

5. STEAM CONSUMPTION TARGET
   250-300 kg steam per MT FFB.
   > 350 kg/MT FFB indicates steam leaks or excessive condensate.

6. EMERGENCY PROCEDURES
   If pressure exceeds 3.5 bar: emergency relief valve activates.
   Do NOT attempt to open vessel doors under any steam pressure.
   All operators must clear 10-metre exclusion zone during pressurisation.
""",

    "SOP_003_OER_Investigation.txt": """
STANDARD OPERATING PROCEDURE — LOW OER INVESTIGATION
SOP No: POM-SOP-003 | Rev: 2 | Date: Jan 2024

1. TRIGGER CONDITIONS
   Investigate when:
   - Daily OER drops > 1.5% below rolling 7-day average
   - Daily OER < 18.0%
   - Shift OER < 17.5% for any single shift

2. OER LOSS SOURCES AND INVESTIGATION TREE

   THEORETICAL OER: 25% (oil in FFB mesocarp)
   ACTUAL OER: typically 20-23%

   Source A — Press Oil Loss (target < 5.5% on FFB):
     Check: fibre oil content in TS analysis.
     High fibre oil → worn press cage, worn screw flight.
     Action: inspect cage, adjust cage clearance (typically 0-2mm).

   Source B — Sludge Oil Loss (target < 0.8% on FFB):
     Check: sludge samples. High oil in sludge = clarifier problem.
     Causes: low clarifier temperature (target 90-95°C), poor dilution,
              high sludge throughput overwhelming centrifuge.
     Action: increase dilution water, check centrifuge discs.

   Source C — Incidental Oil Loss in EFB:
     Check: EFB oil content (target < 0.5%).
     High EFB oil = poor stripping, possibly blunt drum beaters.

   Source D — Unaccounted Loss (spillage, theft):
     Check: flow meters, tank dip readings.

3. INVESTIGATION STEPS

   Step 1: Pull shift-wise OER for last 48 hours.
           Identify which shift/vessel shows the drop.

   Step 2: Review sterilizer cycle charts for that period.
           Were Peak 3 pressures maintained? Any aborted cycles?

   Step 3: Check press cage condition log.
           When were cages last changed? (Typical life: 3000-4000 hours)

   Step 4: Review clarifier temperature logs.
           Was temperature maintained at 90-95°C?

   Step 5: Check FFB quality (ripe_pct) for affected days.
           Correlation: low ripe% → investigate FFB source.

   Step 6: Cross-check with maintenance log.
           Any breakdown on press, clarifier, or depericarper?

4. ROOT CAUSE CATEGORIES
   A. FFB Quality   — coordinate with estate / procurement
   B. Sterilization — adjust cycle parameters, check seals
   C. Extraction    — press maintenance, cage replacement
   D. Clarification — increase temperature, clean strainer
   E. Combined      — escalate to Production Manager

5. REPORTING
   Low OER report due within 4 hours of detection.
   Send to: Mill Manager, Quality Manager, Estate Manager.
""",

    "SOP_004_Boiler_Operations.txt": """
STANDARD OPERATING PROCEDURE — BOILER OPERATIONS
SOP No: POM-SOP-004 | Rev: 4 | Date: Jan 2024

1. FUEL SOURCES
   Primary fuel: Palm Kernel Shell (PKS) + Press Fibre.
   Target fuel blend: 40% PKS, 60% Fibre (by weight).
   Calorific value: Fibre ~3,200 kcal/kg, PKS ~4,500 kcal/kg.
   TEACHING: Never burn wet fibre — moisture > 50% reduces combustion temp.

2. OPERATING PARAMETERS
   Steam Pressure  : 20-28 bar (safety valve set at 32 bar)
   Steam Temp      : 250-280°C (superheated)
   Feed Water Temp : 80-90°C (from deaerator)
   Flue Gas Temp   : 200-240°C (if > 260°C = dirty tubes = lower efficiency)
   Excess O2       : 5-8% (if > 10% = air leak, if < 4% = incomplete combustion)
   Boiler Eff.     : target > 78%

3. DAILY STARTUP SEQUENCE
   07:00 — Verify water level > 1/2 sight glass
   07:05 — Open steam outlet valve slowly (prevent water hammer)
   07:15 — Start induced draft fan, then forced draft fan
   07:20 — Begin fuel feeding at 30% rate
   07:30 — Gradually increase to full load over 30 minutes
   08:00 — Normal operation. Log first reading in DCS.

4. EFFICIENCY MONITORING
   Efficiency = (Useful heat in steam) / (Heat input from fuel) × 100

   Key efficiency losses:
   a) Dry flue gas loss: heat carried out by exhaust (< 7% target)
   b) Moisture in fuel loss: water evaporation from wet fibre
   c) Unburnt carbon loss: incomplete combustion (visible black smoke)
   d) Radiation & convection: surface heat losses

5. LOW EFFICIENCY CAUSES AND ACTIONS

   Boiler Efficiency < 72%:
   Immediate Checks:
   - Flue gas temperature: if > 260°C → soot on tubes → tube cleaning
   - O2 reading: if > 10% → air infiltration → seal inspection
   - Fuel moisture: if fibre > 55% moisture → blend more shell
   - Water level: too high → carryover (wet steam → lower enthalpy)

   Corrective Actions:
   - Soot blowing: use steam lance to clean tube banks (every 8 hours)
   - Air damper adjustment: reduce excess air to 5-7% O2
   - Fuel blend: increase PKS proportion
   - Blowdown: surface blowdown if TDS > 2000 ppm

6. EMERGENCY SHUTDOWN
   Triggers: pressure > 30 bar, water level < minimum, tube rupture
   Procedure: close fuel feed → open bypass valve → reduce load to 20%
              → notify shift supervisor → log event

7. WATER TREATMENT (daily)
   Feed water pH: 8.5-9.5
   Phosphate reserve: 10-20 ppm
   Conductivity: < 200 µS/cm (high = high dissolved solids = scale risk)
   Scale on tubes = reduced heat transfer = efficiency loss of up to 15%
""",
}


def create_sample_documents():
    """Create sample SOP text files if no real PDFs exist."""
    created = 0
    for filename, content in SAMPLE_SOPS.items():
        path = DOC_DIR / filename
        if not path.exists():
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            created += 1
    if created:
        print(f"Created {created} sample SOP documents in {DOC_DIR}")
    return list(DOC_DIR.glob("*.txt")) + list(DOC_DIR.glob("*.pdf"))

# =============================================================================
# STEP 2: DOCUMENT LOADING & CHUNKING
# =============================================================================

def load_and_chunk_documents(doc_dir: Path, chunk_size=800, chunk_overlap=100):
    """
    TEACHING:
    - Loading: parse PDFs/text into raw text strings
    - Chunking: split into overlapping windows so context isn't cut mid-sentence
    - chunk_size=800 tokens ≈ ~600 words — good balance for Q&A
    - chunk_overlap=100 ensures context bridges chunk boundaries
    """
    if not LANGCHAIN_OK:
        return []

    all_docs = []

    # Load TXT files
    for txt_file in doc_dir.glob("*.txt"):
        loader = TextLoader(str(txt_file), encoding="utf-8")
        docs = loader.load()
        for doc in docs:
            doc.metadata["source"] = txt_file.name
            doc.metadata["type"] = "SOP"
        all_docs.extend(docs)

    # Load PDFs (if you have real manuals)
    for pdf_file in doc_dir.glob("*.pdf"):
        loader = PyPDFLoader(str(pdf_file))
        docs = loader.load()
        for doc in docs:
            doc.metadata["source"] = pdf_file.name
            doc.metadata["type"] = "Manual"
        all_docs.extend(docs)

    if not all_docs:
        print("No documents found. Call create_sample_documents() first.")
        return []

    print(f"Loaded {len(all_docs)} documents from {doc_dir}")

    # Chunking
    splitter = RecursiveCharacterTextSplitter(
        chunk_size    = chunk_size,
        chunk_overlap = chunk_overlap,
        separators    = ["\n\n", "\n", ".", " ", ""]
    )
    chunks = splitter.split_documents(all_docs)
    print(f"Split into {len(chunks)} chunks "
          f"(avg size ~{sum(len(c.page_content) for c in chunks)//len(chunks)} chars)")
    return chunks

# =============================================================================
# STEP 3: EMBEDDING & VECTOR STORE
# =============================================================================

def build_vector_store(chunks, persist_dir: Path):
    """
    TEACHING:
    Embeddings convert text into numeric vectors (e.g., 384 dimensions).
    Similar text → similar vectors → close together in vector space.

    We use sentence-transformers/all-MiniLM-L6-v2 — a lightweight but
    powerful model that runs locally (no API key needed).

    ChromaDB is an open-source vector database that stores and retrieves
    chunks by cosine similarity. When you ask a question:
      1. Your question is embedded into a vector
      2. ChromaDB finds the most similar chunk vectors
      3. Those chunks are returned as context
    """
    if not LANGCHAIN_OK:
        return None

    embedding_model = HuggingFaceEmbeddings(
        model_name = "sentence-transformers/all-MiniLM-L6-v2",
        model_kwargs = {"device": "cpu"},
        encode_kwargs = {"normalize_embeddings": True}
    )

    vectorstore = Chroma.from_documents(
        documents        = chunks,
        embedding        = embedding_model,
        persist_directory = str(persist_dir),
        collection_name  = "palm_oil_manuals"
    )
    vectorstore.persist()
    print(f"Vector store built and saved: {persist_dir}")
    print(f"Total vectors stored: {vectorstore._collection.count()}")
    return vectorstore


def load_vector_store(persist_dir: Path):
    """Load existing vector store from disk."""
    if not LANGCHAIN_OK:
        return None

    embedding_model = HuggingFaceEmbeddings(
        model_name = "sentence-transformers/all-MiniLM-L6-v2",
        model_kwargs = {"device": "cpu"},
        encode_kwargs = {"normalize_embeddings": True}
    )
    return Chroma(
        persist_directory = str(persist_dir),
        embedding_function = embedding_model,
        collection_name = "palm_oil_manuals"
    )

# =============================================================================
# STEP 4: LLM INTEGRATION (Claude / OpenAI / Fallback)
# =============================================================================

SYSTEM_PROMPT = """You are PalmBot, an expert AI assistant for palm oil mill operations.
You answer questions using the provided context from plant manuals, SOPs, and operational data.

IMPORTANT RULES:
1. Always cite the source document and section when answering.
2. If the answer is not in the provided context, say so clearly.
3. For safety-critical questions (boiler, steam, pressure), always recommend
   consulting the shift supervisor before acting.
4. Use metric units (MT, bar, °C) throughout.
5. When asked about KPIs like OER or KER, explain the target values.
"""

def call_llm(question: str, context: str, conversation_history: list = None) -> str:
    """
    TEACHING: This function is the "G" in RAG (Generation).
    It takes the retrieved context + the user's question and calls an LLM.

    We support Claude (Anthropic) and OpenAI. If neither API key is set,
    we return the raw context as a fallback (still useful!).
    """
    messages = conversation_history or []

    user_message = f"""
Context from plant manuals and SOPs:
{context}

Question: {question}

Please answer based on the context above. Cite the source document where relevant.
"""

    # Try Claude first
    if ANTHROPIC_OK and os.environ.get("ANTHROPIC_API_KEY"):
        client = anthropic.Anthropic()
        response = client.messages.create(
            model     = "claude-opus-4-6",
            max_tokens = 1024,
            system    = SYSTEM_PROMPT,
            messages  = messages + [{"role": "user", "content": user_message}]
        )
        return response.content[0].text

    # Try OpenAI
    if OPENAI_OK and os.environ.get("OPENAI_API_KEY"):
        client = OpenAI()
        all_messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        all_messages.extend(messages)
        all_messages.append({"role": "user", "content": user_message})
        response = client.chat.completions.create(
            model      = "gpt-4o",
            messages   = all_messages,
            max_tokens = 1024,
        )
        return response.choices[0].message.content

    # Fallback: return context directly (demo mode)
    return f"""[DEMO MODE — No API key set]

Relevant information found in plant manuals:

{context}

To get an AI-generated answer, set ANTHROPIC_API_KEY or OPENAI_API_KEY
in your environment variables.
"""

# =============================================================================
# STEP 5: THE RAG CHATBOT CLASS
# =============================================================================

class PalmOilRAGChatbot:
    """
    TEACHING: This class ties everything together.

    Usage:
      bot = PalmOilRAGChatbot()
      answer = bot.ask("What is the target OER for a palm oil mill?")
      answer = bot.ask("How do I investigate low boiler efficiency?")

    The conversation history is maintained so you can ask follow-up questions:
      "What causes the pressure problem you mentioned?"
    """

    def __init__(self, rebuild_index=False):
        print("Initialising PalmBot RAG Chatbot...")
        self.conversation_history = []
        self.vectorstore = None

        if not LANGCHAIN_OK:
            print("LangChain not available — running in basic mode.")
            return

        # Create sample documents if needed
        create_sample_documents()

        # Build or load vector store
        if rebuild_index or not (CHROMA_DIR / "chroma.sqlite3").exists():
            print("Building vector index...")
            chunks = load_and_chunk_documents(DOC_DIR)
            if chunks:
                self.vectorstore = build_vector_store(chunks, CHROMA_DIR)
        else:
            print("Loading existing vector index...")
            self.vectorstore = load_vector_store(CHROMA_DIR)

        if self.vectorstore:
            print(f"PalmBot ready. Indexed documents: {DOC_DIR}")
        else:
            print("PalmBot running without vector store (fallback mode).")

    def retrieve_context(self, question: str, k: int = 4) -> tuple:
        """
        TEACHING: k=4 means we retrieve the 4 most similar chunks.
        More chunks = more context but longer prompt = higher API cost.
        """
        if not self.vectorstore:
            return "No vector store available.", []

        docs = self.vectorstore.similarity_search(question, k=k)
        context_parts = []
        sources = []
        for i, doc in enumerate(docs, 1):
            source = doc.metadata.get("source", "Unknown")
            context_parts.append(f"[Source {i}: {source}]\n{doc.page_content}")
            sources.append(source)
        return "\n\n".join(context_parts), sources

    def ask(self, question: str) -> dict:
        """
        Main interface. Returns answer + sources + retrieved context.
        """
        print(f"\nQuestion: {question}")

        # Retrieve
        context, sources = self.retrieve_context(question)

        # Generate
        answer = call_llm(question, context, self.conversation_history)

        # Update conversation history
        self.conversation_history.append({"role": "user",    "content": question})
        self.conversation_history.append({"role": "assistant","content": answer})

        # Keep history bounded (last 10 turns)
        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]

        result = {
            "question":  question,
            "answer":    answer,
            "sources":   list(set(sources)),
            "timestamp": datetime.now().isoformat(),
        }
        print(f"\nAnswer:\n{answer}")
        if sources:
            print(f"\nSources: {', '.join(set(sources))}")

        return result

    def reset_conversation(self):
        """Clear conversation memory (start a new chat)."""
        self.conversation_history = []
        print("Conversation history cleared.")


# =============================================================================
# DEMO QUERIES
# =============================================================================

DEMO_QUESTIONS = [
    "What is OER and what is the target value for a palm oil mill?",
    "My OER dropped below 18% today. What should I investigate first?",
    "What are the 3 peaks in the sterilization cycle and why are they important?",
    "What causes high FFA in CPO and how can I prevent it?",
    "Boiler efficiency dropped to 65%. What are the likely causes?",
    "How is FFB quality score calculated?",
]

if __name__ == "__main__":
    print("=" * 60)
    print("Palm Oil Mill RAG Chatbot — PalmBot")
    print("=" * 60)

    bot = PalmOilRAGChatbot(rebuild_index=True)

    print("\n" + "="*60)
    print("DEMO: Answering sample questions")
    print("="*60)

    for question in DEMO_QUESTIONS[:3]:
        result = bot.ask(question)
        print("-" * 60)

    print("\n" + "="*60)
    print("Interactive mode (type 'quit' to exit)")
    print("="*60)
    while True:
        user_input = input("\nYou: ").strip()
        if user_input.lower() in ("quit", "exit", "q"):
            break
        if not user_input:
            continue
        if user_input.lower() == "reset":
            bot.reset_conversation()
            continue
        bot.ask(user_input)
