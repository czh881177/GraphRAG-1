"""
提瓦特GraphRAG问答系统 - FastAPI后端（进程内查询引擎，高速响应）
启动时一次性加载索引并构建local/global查询引擎，常驻复用，查询即时响应
"""
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

# 项目根目录
PROJECT_ROOT = Path(__file__).parent


# ==================== GraphRAG查询引擎（启动时构建一次）====================
class GraphRAGIndex:
    """GraphRAG索引 + 查询引擎，进程内常驻复用"""

    def __init__(self):
        self.config = None
        self.local_engine = None
        self.global_engine = None
        self.stats = {"entities": 0, "relationships": 0, "documents": 0}
        self._loaded = False

    async def load(self):
        """加载配置和索引，构建并缓存local/global查询引擎（只执行一次）"""
        from graphrag.config.embeddings import entity_description_embedding
        from graphrag.config.load_config import load_config
        from graphrag.query.context_builder.entity_extraction import EntityVectorStoreKey
        from graphrag.query.factory import get_local_search_engine, get_global_search_engine
        from graphrag.query.indexer_adapters import (
            read_indexer_communities,
            read_indexer_entities,
            read_indexer_relationships,
            read_indexer_reports,
            read_indexer_text_units,
        )
        from graphrag.utils.api import (
            create_storage_from_config,
            get_embedding_store,
            load_search_prompt,
        )
        from graphrag.utils.storage import load_table_from_storage

        self.config = load_config(PROJECT_ROOT)
        storage = create_storage_from_config(self.config.output)

        # 一次性加载所有索引表
        entities = await load_table_from_storage(name="entities", storage=storage)
        relationships = await load_table_from_storage(name="relationships", storage=storage)
        community_reports = await load_table_from_storage(name="community_reports", storage=storage)
        communities = await load_table_from_storage(name="communities", storage=storage)
        text_units = await load_table_from_storage(name="text_units", storage=storage)

        self.stats = {
            "entities": len(entities),
            "relationships": len(relationships),
            "documents": len(text_units),
        }

        # 社区层级（GraphRAG CLI默认2）
        community_level = 2

        # 构建向量库（实体描述嵌入）
        vector_store_args = {}
        for index, store in self.config.vector_store.items():
            vector_store_args[index] = store.model_dump()
        embedding_store = get_embedding_store(
            config_args=vector_store_args,
            embedding_name=entity_description_embedding,
        )

        # 转换DataFrame为data_model对象
        entities_ = read_indexer_entities(entities, communities, community_level)
        relationships_ = read_indexer_relationships(relationships)
        reports_ = read_indexer_reports(community_reports, communities, community_level)
        text_units_ = read_indexer_text_units(text_units)

        # 构建并缓存local查询引擎
        local_prompt = load_search_prompt(PROJECT_ROOT, self.config.local_search.prompt)
        self.local_engine = get_local_search_engine(
            config=self.config,
            reports=reports_,
            text_units=text_units_,
            entities=entities_,
            relationships=relationships_,
            covariates={"claims": []},
            description_embedding_store=embedding_store,
            response_type="multiple paragraphs",
            system_prompt=local_prompt,
        )

        # 构建并缓存global查询引擎
        communities_ = read_indexer_communities(communities, community_reports)
        self.global_engine = get_global_search_engine(
            config=self.config,
            reports=reports_,
            entities=entities_,
            communities=communities_,
            response_type="multiple paragraphs",
        )

        self._loaded = True


# 全局索引实例（进程内常驻）
g_index = GraphRAGIndex()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动时预加载索引并构建查询引擎（仅一次）"""
    print("正在构建GraphRAG查询引擎（仅一次，首次约10-30秒）...")
    await g_index.load()
    print(f"查询引擎就绪：{g_index.stats['entities']}实体, "
          f"{g_index.stats['relationships']}关系, "
          f"{g_index.stats['documents']}文档")
    yield
    g_index.local_engine = None
    g_index.global_engine = None
    g_index._loaded = False


app = FastAPI(title="提瓦特GraphRAG问答系统", version="3.0", lifespan=lifespan)

# 挂载静态文件（前端页面）
app.mount("/static", StaticFiles(directory=str(PROJECT_ROOT / "static")), name="static")

# 允许跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    """问答请求体"""
    query: str
    method: str = "local"  # local=局部关系查询, global=宏观全局查询


class QueryResponse(BaseModel):
    """问答响应体"""
    answer: str
    method: str
    query: str


@app.get("/")
async def root():
    """根路径直接打开前端页面"""
    return FileResponse(str(PROJECT_ROOT / "static" / "YuanShen_graphRAG.html"))


@app.get("/health")
async def health():
    """健康检查"""
    return {"status": "ok", "message": "提瓦特GraphRAG问答系统运行中"}


@app.get("/stats")
async def stats():
    """返回图谱统计信息"""
    if not g_index._loaded:
        return {"entities": "--", "relationships": "--", "documents": "--"}
    return g_index.stats


@app.get("/graph-data")
async def graph_data(max_nodes: int = 80, max_links: int = 220):
    """返回关系图谱数据（角色/神明实体及其关系），供前端ECharts力导向图渲染"""
    import pandas as pd
    if not g_index._loaded:
        await g_index.load()

    entities = pd.read_parquet(PROJECT_ROOT / "output" / "entities.parquet")
    relationships = pd.read_parquet(PROJECT_ROOT / "output" / "relationships.parquet")

    # 优先保留 角色/神明 类型，其他类型按degree补充
    focus_types = {"角色", "神明"}
    name_to_type = dict(zip(entities["title"], entities["type"]))

    # 收集边涉及的实体
    node_degree: dict[str, float] = {}
    links = []
    for _, row in relationships.iterrows():
        s, t = row["source"], row["target"]
        node_degree[s] = node_degree.get(s, 0) + row.get("weight", 1)
        node_degree[t] = node_degree.get(t, 0) + row.get("weight", 1)

    # 节点选取：角色/神明优先，其余按degree降序补足
    focus_nodes = [n for n in name_to_type if name_to_type.get(n) in focus_types]
    others = [n for n in name_to_type if name_to_type.get(n) not in focus_types]
    others.sort(key=lambda n: -node_degree.get(n, 0))
    chosen = set(focus_nodes[: max_nodes // 2] + others[: max_nodes - len(focus_nodes[: max_nodes // 2])])

    # 构建边（只保留两端都在chosen内的）
    link_count = 0
    final_links = []
    seen = set()
    for _, row in relationships.iterrows():
        s, t = row["source"], row["target"]
        if s in chosen and t in chosen and (s, t) not in seen and (t, s) not in seen:
            full = str(row.get("description", "") or "").strip()
            # 截断短标签用于边显示，完整描述供点击时展示
            label = full if len(full) <= 12 else full[:12] + "…"
            final_links.append({"source": s, "target": t, "label": label, "relDesc": full})
            seen.add((s, t)); seen.add((t, s))
            link_count += 1
            if link_count >= max_links:
                break

    # 节点构建
    type_order = {"角色": 0, "神明": 1, "势力组织": 2, "国家": 3, "地点": 4, "元素": 5}
    nodes = []
    for n in sorted(chosen, key=lambda x: -node_degree.get(x, 0)):
        t = name_to_type.get(n, "其他")
        nodes.append({
            "id": n,
            "name": n,
            "type": t,
            "symbolSize": 12 + min(18, int(node_degree.get(n, 0)) // 2),
            "rank": type_order.get(t, 6),
        })

    return {"nodes": nodes, "links": final_links}


@app.post("/query", response_model=QueryResponse)
async def query(request: QueryRequest):
    """
    问答接口（进程内查询引擎，响应快）
    - method=local: 基于实体关系的局部查询
    - method=global: 基于社区报告的全局查询
    """
    if not g_index._loaded:
        await g_index.load()

    if request.method == "global":
        result = await g_index.global_engine.search(request.query)
    else:
        result = await g_index.local_engine.search(request.query)

    answer = str(result.response) if result and result.response else "未找到相关答案"
    # 清理GraphRAG自带的数据引用标注，如 [Data: Entities (...); Relationships (...)]
    answer = _clean_data_marks(answer)
    return QueryResponse(
        answer=answer,
        method=request.method,
        query=request.query,
    )


def _clean_data_marks(text: str) -> str:
    """去除回答中GraphRAG注入的 [Data: ...] 引用标注及多余空行"""
    import re
    # 去掉 [Data: ...] 标注（含嵌套括号）
    cleaned = re.sub(r"\[Data:[^\]\[]*\]", "", text)
    # 去掉可能遗留的引用来源标记 [Sources: ...] 或 (Sources ...)
    cleaned = re.sub(r"\[Sources?:[^\]\[]*\]", "", cleaned)
    # 压缩多余空行
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


if __name__ == "__main__":
    import uvicorn
    print("=" * 50)
    print("提瓦特GraphRAG问答系统 v3.0（进程内查询引擎）")
    print("访问 http://localhost:8000 查看API文档")
    print("前端页面: http://localhost:8000/static/index.html")
    print("=" * 50)
    uvicorn.run(app, host="0.0.0.0", port=8000)
