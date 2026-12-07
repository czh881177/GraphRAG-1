# 提瓦特 GraphRAG 问答系统

基于 Microsoft GraphRAG 构建的原神（提瓦特）世界观知识图谱问答系统。通过知识图谱 + 语义检索，实现对原神角色、剧情、势力、地点的智能问答。

## 系统架构

```
用户提问 → FastAPI后端 → GraphRAG查询引擎
                          ├─ 实体关系图谱（411实体 / 1099关系）
                          ├─ 社区报告（101个社区）
                          ├─ 语义嵌入（LanceDB向量库）
                          └─ DeepSeek LLM生成回答
```

## 技术栈

- **GraphRAG 2.7.2** - 知识图谱构建与查询
- **DeepSeek API** - 大语言模型（对话/抽取）
- **SiliconFlow API** - 文本嵌入（BAAI/bge-m3, 1024维）
- **FastAPI** - 后端HTTP服务
- **LanceDB** - 向量数据库
- **HTML/JS** - 前端对话界面

## 环境要求

- Python 3.12（不支持3.13+，GraphRAG依赖兼容性问题）
- Windows / Linux / macOS
- DeepSeek API Key
- SiliconFlow API Key（用于embedding）

## 快速开始

### 1. 安装依赖

```bash
# 创建虚拟环境
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux/macOS

# 安装依赖
pip install graphrag==2.7.2 pandas python-dotenv fastapi uvicorn
```

### 2. 配置API Key

创建 `.env` 文件：

```env
GRAPHRAG_API_KEY=sk-your-deepseek-key
SILICONFLOW_API_KEY=sk-your-siliconflow-key
```

### 3. 构建索引

```bash
python -m graphrag index --root .
```

索引构建完成后，`output/` 目录会生成：
- `entities.parquet` - 实体表
- `relationships.parquet` - 关系表
- `community_reports.parquet` - 社区报告
- `lancedb/` - 向量数据库

### 4. 启动服务

```bash
python app.py
```

服务启动后访问：
- 前端页面：http://localhost:8000/static/index.html
- API文档：http://localhost:8000/docs

## API接口

### POST /query

问答接口

**请求体：**
```json
{
  "query": "温迪掌管什么元素？",
  "method": "local"
}
```

- `method`: `local`（局部关系查询）或 `global`（宏观全局查询）

**响应：**
```json
{
  "answer": "温迪掌管的是风元素...",
  "method": "local",
  "query": "温迪掌管什么元素？"
}
```

### GET /stats

返回图谱统计信息

### GET /

健康检查

## 目录结构

```
graphRAG-1/
├── app.py                  # FastAPI后端
├── settings.yaml           # GraphRAG配置
├── .env                    # API密钥
├── input/                  # 语料库（94个文件，8.3万字）
│   ├── 角色/               # 角色设定（54个）
│   ├── 地点/               # 地理设定（19个）
│   ├── 势力/               # 势力组织（8个）
│   ├── 事件/               # 剧情事件（6个）
│   ├── 世界观/             # 基础设定（4个）
│   └── 物品/               # 物品道具（3个）
├── prompts/                # 自定义Prompt（12个）
├── output/                 # 索引构建产物
│   ├── entities.parquet
│   ├── relationships.parquet
│   ├── community_reports.parquet
│   └── lancedb/
├── static/
│   └── index.html          # 前端对话页面
└── README.md
```

## 语料覆盖范围

- **蒙德**：温迪、琴、迪卢克、凯亚、安柏等
- **璃月**：钟离、胡桃、凝光、刻晴、甘雨等
- **稻妻**：雷电将军、八重神子、神里绫华、枫原万叶等
- **须弥**：纳西妲、艾尔海森、赛诺、提纳里等
- **枫丹**：芙宁娜、那维莱特、林尼、克洛琳德等
- **纳塔**：玛薇卡、伊安珊等
- **至冬/愚人众**：冰之女皇、达达利亚、散兵等
- **世界观**：旅行者、派蒙、神之心、深渊教团等

## 自定义Schema

### 实体类型
角色、神明、国家、势力组织、地点、元素

### 关系类型
所属国家、隶属于、是眷属、掌管元素、担任职位、友好、敌对

## 已知问题与注意事项

1. **DeepSeek不支持json_object**：已通过修改源码（community_reports_extractor.py）解决，改用纯文本输出+手动JSON解析
2. **首次查询较慢**：GraphRAG查询需要加载图谱和向量库，首次查询约10-30秒
3. **API费用**：索引构建和问答都会调用DeepSeek和SiliconFlow API，产生少量费用
4. **语料为设定摘要**：当前语料为世界观设定的精简版，非完整剧情文本

## 演示问题

- 温迪掌管什么元素？
- 钟离是哪个国家的神明？
- 雷电将军追求什么理念？
- 纳西妲是什么神？
- 愚人众的目的是什么？
- 神之眼有什么用？
