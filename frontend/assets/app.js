const { createApp, ref, reactive, computed, watch, onMounted, nextTick } = Vue;

const API = '';  // same origin

createApp({
    setup() {
        // --- State ---
        const sidebarCollapsed = ref(false);
        const workflows = ref([]);
        const templates = ref([]);
        const currentWorkflow = ref(null);
        const selectedNode = ref(null);
        const nodeTypes = ref([]);

        const saveStatus = ref('');
        const saveStatusText = ref('');
        const running = ref(false);
        const lastResult = ref(null);
        const showResult = ref(false);
        const showJsonImport = ref(false);
        const showInputDialog = ref(false);
        const importJson = ref('');
        const inputJson = ref('{}');

        const nodeExecStatus = ref({});

        // Phase 2 state
        const showSettings = ref(false);
        const globalSettings = reactive({
            apikey_deepseek: '',
            apikey_qwen: '',
            apikey_openai: '',
        });
        const executions = ref([]);
        const showScheduleDialog = ref(false);
        const scheduleInput = ref('');

        // Canvas state
        const zoom = ref(1);
        const pan = reactive({ x: 0, y: 0 });
        const canvasSvg = ref(null);
        const nodeWidth = 200;

        // Drag state
        let isPanning = false;
        let panStart = { x: 0, y: 0 };
        let draggingNode = null;
        let dragOffset = { x: 0, y: 0 };

        // Connect state
        const connecting = ref(false);
        const connectingPath = ref('');
        let connectSource = null;
        let connectSourceHandle = 'default';

        // Computed
        const currentNodes = computed(() => {
            if (!currentWorkflow.value) return [];
            const g = currentWorkflow.value.graph || {};
            return g.nodes || [];
        });

        const currentEdges = computed(() => {
            if (!currentWorkflow.value) return [];
            const g = currentWorkflow.value.graph || {};
            return g.edges || [];
        });

        // --- API ---
        async function fetchWorkflows() {
            const res = await fetch(`${API}/api/workflows`);
            workflows.value = await res.json();
        }

        async function fetchTemplates() {
            const res = await fetch(`${API}/api/templates`);
            templates.value = await res.json();
        }

        async function fetchNodeTypes() {
            const res = await fetch(`${API}/api/node-types`);
            nodeTypes.value = await res.json();
        }

        async function createWorkflow() {
            const res = await fetch(`${API}/api/workflows`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: '新工作流', graph: { nodes: [], edges: [] } })
            });
            const data = await res.json();
            await fetchWorkflows();
            await loadWorkflow(data.id);
        }

        async function loadWorkflow(id) {
            const res = await fetch(`${API}/api/workflows/${id}`);
            currentWorkflow.value = await res.json();
            selectedNode.value = null;
            nodeExecStatus.value = {};
            lastResult.value = null;
            showResult.value = false;
            scheduleInput.value = currentWorkflow.value.schedule || '';
            fetchExecutions(id);
        }

        async function fetchExecutions(workflowId) {
            const res = await fetch(`${API}/api/workflows/${workflowId}/executions`);
            executions.value = await res.json();
        }

        async function loadExecution(execId) {
            const res = await fetch(`${API}/api/executions/${execId}`);
            const data = await res.json();
            lastResult.value = data;
            nodeExecStatus.value = data.node_results || {};
            showResult.value = true;
        }

        function formatTime(ts) {
            if (!ts) return '';
            const d = new Date(ts * 1000);
            return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
        }

        async function fetchSettings() {
            const res = await fetch(`${API}/api/settings`);
            const data = await res.json();
            Object.assign(globalSettings, data);
        }

        async function saveSettings() {
            try {
                await fetch(`${API}/api/settings`, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({...globalSettings}),
                });
            } catch(e) { console.error('saveSettings', e); }
            showSettings.value = false;
        }

        async function saveSchedule() {
            if (!currentWorkflow.value) {
                showScheduleDialog.value = false;
                return;
            }
            try {
                await fetch(`${API}/api/workflows/${currentWorkflow.value.id}/schedule`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ schedule: scheduleInput.value }),
                });
                currentWorkflow.value.schedule = scheduleInput.value;
                fetchWorkflows();
            } catch(e) { console.error('saveSchedule', e); }
            showScheduleDialog.value = false;
        }

        let saveTimeout = null;
        async function saveWorkflow() {
            if (!currentWorkflow.value) return;
            saveStatus.value = 'saving';
            saveStatusText.value = '保存中...';

            clearTimeout(saveTimeout);
            saveTimeout = setTimeout(async () => {
                try {
                    await fetch(`${API}/api/workflows/${currentWorkflow.value.id}`, {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            name: currentWorkflow.value.name,
                            description: currentWorkflow.value.description,
                            graph: currentWorkflow.value.graph,
                            variables: currentWorkflow.value.variables,
                        })
                    });
                    saveStatus.value = 'saved';
                    saveStatusText.value = '已保存';
                    fetchWorkflows();
                    setTimeout(() => { saveStatusText.value = ''; }, 2000);
                } catch (e) {
                    saveStatus.value = 'error';
                    saveStatusText.value = '保存失败';
                }
            }, 500);
        }

        function onConfigChange() {
            // Sync HTTP headers/body strings to config
            if (selectedNode.value && selectedNode.value.type === 'http') {
                const cfg = selectedNode.value.data.config;
                try { cfg.headers = JSON.parse(cfg._headers_str || '{}'); } catch {}
                try { cfg.body = JSON.parse(cfg._body_str || '{}'); } catch {}
            }
            saveWorkflow();
        }

        // --- Nodes ---
        function nodeIcon(type) {
            const icons = { llm: '🤖', http: '🌐', code: '💻', condition: '🔀', template: '📝' };
            return icons[type] || '⬜';
        }

        function nodeLabel(type) {
            const labels = { llm: '大模型', http: 'HTTP请求', code: '代码执行', condition: '条件分支', template: '文本模板' };
            return labels[type] || type;
        }

        function getNodeHeight(node) {
            return 80;
        }

        function getNodeLabel(nodeId) {
            const nodes = currentNodes.value;
            const n = nodes.find(n => n.id === nodeId);
            return n ? (n.data.label || nodeLabel(n.type)) : nodeId;
        }

        function selectNode(node) {
            selectedNode.value = node;
            // init HTTP string fields
            if (node.type === 'http') {
                const cfg = node.data.config;
                if (!cfg._headers_str) cfg._headers_str = JSON.stringify(cfg.headers || {}, null, 2);
                if (!cfg._body_str) cfg._body_str = JSON.stringify(cfg.body || {}, null, 2);
            }
            // init condition
            if (node.type === 'condition') {
                if (!node.data.config.conditions) node.data.config.conditions = [];
                if (!node.data.config.logic) node.data.config.logic = 'and';
            }
        }

        function deleteNode(nodeId) {
            if (!currentWorkflow.value) return;
            const g = currentWorkflow.value.graph;
            g.nodes = g.nodes.filter(n => n.id !== nodeId);
            g.edges = g.edges.filter(e => e.source !== nodeId && e.target !== nodeId);
            if (selectedNode.value && selectedNode.value.id === nodeId) {
                selectedNode.value = null;
            }
            saveWorkflow();
        }

        function addCondition() {
            if (!selectedNode.value) return;
            if (!selectedNode.value.data.config.conditions) {
                selectedNode.value.data.config.conditions = [];
            }
            selectedNode.value.data.config.conditions.push({
                field: '', operator: 'eq', value: ''
            });
            onConfigChange();
        }

        function removeCondition(idx) {
            selectedNode.value.data.config.conditions.splice(idx, 1);
            onConfigChange();
        }

        // --- Drag & Drop nodes from palette ---
        function onDragStart(event, type) {
            event.dataTransfer.setData('node-type', type);
        }

        function onDrop(event) {
            const type = event.dataTransfer.getData('node-type');
            if (!type || !currentWorkflow.value) return;

            const rect = canvasSvg.value.getBoundingClientRect();
            const x = (event.clientX - rect.left - pan.x) / zoom.value;
            const y = (event.clientY - rect.top - pan.y) / zoom.value;

            const node = {
                id: type + '_' + Date.now().toString(36),
                type: type,
                position: { x: Math.round(x), y: Math.round(y) },
                data: {
                    label: nodeLabel(type),
                    config: getDefaultConfig(type),
                }
            };

            if (!currentWorkflow.value.graph.nodes) currentWorkflow.value.graph.nodes = [];
            currentWorkflow.value.graph.nodes.push(node);
            saveWorkflow();
        }

        function getDefaultConfig(type) {
            switch (type) {
                case 'llm': return { provider: 'deepseek', api_key: '', system_prompt: '', user_prompt: '', temperature: 0.7, max_tokens: 2000 };
                case 'http': return { method: 'GET', url: '', headers: {}, body: {}, timeout: 30, _headers_str: '{}', _body_str: '{}' };
                case 'code': return { code: '# inputs 包含上游节点数据\n# 设置 output 变量作为输出\noutput = {"result": "hello"}' };
                case 'condition': return { conditions: [], logic: 'and' };
                case 'template': return { template: '' };
                default: return {};
            }
        }

        // --- Node dragging ---
        function onNodeMouseDown(event, node) {
            draggingNode = node;
            const rect = canvasSvg.value.getBoundingClientRect();
            dragOffset.x = (event.clientX - rect.left - pan.x) / zoom.value - node.position.x;
            dragOffset.y = (event.clientY - rect.top - pan.y) / zoom.value - node.position.y;
        }

        // --- Canvas pan ---
        function onCanvasMouseDown(event) {
            if (draggingNode || connecting.value) return;
            isPanning = true;
            panStart.x = event.clientX - pan.x;
            panStart.y = event.clientY - pan.y;
        }

        function onCanvasMouseMove(event) {
            if (draggingNode) {
                const rect = canvasSvg.value.getBoundingClientRect();
                draggingNode.position.x = Math.round((event.clientX - rect.left - pan.x) / zoom.value - dragOffset.x);
                draggingNode.position.y = Math.round((event.clientY - rect.top - pan.y) / zoom.value - dragOffset.y);
                return;
            }
            if (connecting.value) {
                const rect = canvasSvg.value.getBoundingClientRect();
                const mx = (event.clientX - rect.left - pan.x) / zoom.value;
                const my = (event.clientY - rect.top - pan.y) / zoom.value;
                const sn = currentNodes.value.find(n => n.id === connectSource);
                if (sn) {
                    const sx = sn.position.x + nodeWidth;
                    const sy = sn.position.y + 40;
                    connectingPath.value = bezierPath(sx, sy, mx, my);
                }
                return;
            }
            if (isPanning) {
                pan.x = event.clientX - panStart.x;
                pan.y = event.clientY - panStart.y;
            }
        }

        function onCanvasMouseUp(event) {
            if (draggingNode) {
                draggingNode = null;
                saveWorkflow();
            }
            if (connecting.value) {
                connecting.value = false;
                connectingPath.value = '';
                connectSource = null;
            }
            isPanning = false;
        }

        function onCanvasWheel(event) {
            event.preventDefault();
            const delta = event.deltaY > 0 ? -0.05 : 0.05;
            zoom.value = Math.max(0.3, Math.min(2, zoom.value + delta));
        }

        // --- Connections ---
        function startConnect(event, nodeId, handle) {
            connecting.value = true;
            connectSource = nodeId;
            connectSourceHandle = handle;
        }

        function endConnect(targetId) {
            if (!connecting.value || !connectSource || connectSource === targetId) return;
            // Check duplicate
            const edges = currentWorkflow.value.graph.edges || [];
            const exists = edges.find(e =>
                e.source === connectSource && e.target === targetId && (e.sourceHandle || 'default') === connectSourceHandle
            );
            if (!exists) {
                edges.push({
                    source: connectSource,
                    target: targetId,
                    sourceHandle: connectSourceHandle,
                });
                currentWorkflow.value.graph.edges = edges;
                saveWorkflow();
            }
            connecting.value = false;
            connectingPath.value = '';
            connectSource = null;
        }

        function removeEdge(edge) {
            const edges = currentWorkflow.value.graph.edges;
            const idx = edges.indexOf(edge);
            if (idx >= 0) {
                edges.splice(idx, 1);
                saveWorkflow();
            }
        }

        function getEdgePath(edge) {
            const nodes = currentNodes.value;
            const sn = nodes.find(n => n.id === edge.source);
            const tn = nodes.find(n => n.id === edge.target);
            if (!sn || !tn) return '';

            const sx = sn.position.x + nodeWidth;
            let sy = sn.position.y + 40;
            if (edge.sourceHandle === 'true') sy = sn.position.y + 28;
            if (edge.sourceHandle === 'false') sy = sn.position.y + 52;

            const tx = tn.position.x;
            const ty = tn.position.y + 40;

            return bezierPath(sx, sy, tx, ty);
        }

        function bezierPath(sx, sy, tx, ty) {
            const dx = Math.abs(tx - sx);
            const cpx = Math.max(50, dx * 0.5);
            return `M ${sx} ${sy} C ${sx + cpx} ${sy}, ${tx - cpx} ${ty}, ${tx} ${ty}`;
        }

        // --- Run ---
        function runWorkflow() {
            showInputDialog.value = true;
        }

        async function doRun() {
            showInputDialog.value = false;
            if (!currentWorkflow.value) return;

            let input = {};
            try { input = JSON.parse(inputJson.value || '{}'); } catch {}

            running.value = true;
            nodeExecStatus.value = {};
            lastResult.value = null;

            try {
                const res = await fetch(`${API}/api/workflows/${currentWorkflow.value.id}/run`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ input_data: input })
                });
                const data = await res.json();
                if (!res.ok) {
                    lastResult.value = { status: 'failed', error: data.detail || '执行失败' };
                } else {
                    lastResult.value = data;
                    nodeExecStatus.value = data.node_results || {};
                }
                showResult.value = true;
            } catch (e) {
                lastResult.value = { status: 'failed', error: e.message };
                showResult.value = true;
            } finally {
                running.value = false;
                if (currentWorkflow.value) fetchExecutions(currentWorkflow.value.id);
            }
        }

        // --- Templates ---
        async function useTemplate(t) {
            const res = await fetch(`${API}/api/workflows`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    name: t.name,
                    description: t.description,
                    graph: t.graph,
                })
            });
            const data = await res.json();
            await fetchWorkflows();
            await loadWorkflow(data.id);
        }

        // --- Import/Export ---
        function exportWorkflow() {
            if (!currentWorkflow.value) return;
            const data = {
                name: currentWorkflow.value.name,
                description: currentWorkflow.value.description,
                graph: currentWorkflow.value.graph,
                variables: currentWorkflow.value.variables,
            };
            const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `${currentWorkflow.value.name || 'workflow'}.json`;
            a.click();
            URL.revokeObjectURL(url);
        }

        function doImport() {
            try {
                const data = JSON.parse(importJson.value);
                if (currentWorkflow.value) {
                    currentWorkflow.value.graph = data.graph || data;
                    if (data.name) currentWorkflow.value.name = data.name;
                    saveWorkflow();
                }
                showJsonImport.value = false;
                importJson.value = '';
            } catch (e) {
                alert('JSON解析失败: ' + e.message);
            }
        }

        // --- Init ---
        onMounted(() => {
            fetchWorkflows();
            fetchTemplates();
            fetchNodeTypes();
            fetchSettings();

            // 原生事件桥接 — 绕过Vue事件在modal中的问题
            document.addEventListener('settings-save', () => saveSettings());
            document.addEventListener('settings-cancel', () => { showSettings.value = false; });
        });

        return {
            sidebarCollapsed, workflows, templates, currentWorkflow, selectedNode, nodeTypes,
            saveStatus, saveStatusText, running, lastResult, showResult,
            showJsonImport, showInputDialog, importJson, inputJson,
            nodeExecStatus, zoom, pan, canvasSvg, nodeWidth,
            currentNodes, currentEdges, connecting, connectingPath,

            showSettings, globalSettings, executions, showScheduleDialog, scheduleInput,
            fetchExecutions, loadExecution, formatTime, fetchSettings, saveSettings, saveSchedule,
            createWorkflow, loadWorkflow, saveWorkflow, onConfigChange,
            nodeIcon, nodeLabel, getNodeHeight, getNodeLabel, selectNode, deleteNode,
            addCondition, removeCondition,
            onDragStart, onDrop,
            onNodeMouseDown, onCanvasMouseDown, onCanvasMouseMove, onCanvasMouseUp, onCanvasWheel,
            startConnect, endConnect, removeEdge, getEdgePath,
            runWorkflow, doRun, useTemplate, exportWorkflow, doImport,
        };
    }
}).mount('#app');
