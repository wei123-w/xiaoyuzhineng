using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Collections.Concurrent;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;
using ArcGIS.Core.Data;
using ArcGIS.Core.Geometry;
using ArcGIS.Desktop.Core;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Framework;
using Pane = ArcGIS.Desktop.Framework.Contracts.Pane;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Layouts;
using ArcGIS.Desktop.Mapping;

namespace XiaoYuGIS.AddIn;

internal class XiaoYuPaneViewModel : ArcGIS.Desktop.Framework.Contracts.DockPane
{
    private const string DockPaneId = "XiaoYuGIS_RightDockPane";
    protected XiaoYuPaneViewModel() { }
}

public partial class XiaoYuPaneView : UserControl
{
    private sealed record InlineConfirmation(Border Card, Task<bool> Decision, Action Cancel);
    private sealed record ChatAttachment(string Name, string Path, string Kind, string Content = "", string MediaType = "", string DataBase64 = "");
    private sealed record ToolCatalogEntry(string Name, string ToolId, string Toolbox);
    private sealed record UndoCapture(string TaskId, string ActionId, string ProjectUri, string TargetKey, string Description, string BeforeJson);

    internal static XiaoYuPaneView? ActiveView { get; private set; }
    private static readonly HttpClient Client = new() { Timeout = TimeSpan.FromMinutes(11) };
    private readonly DispatcherTimer _timer;
    private readonly DispatcherTimer _heartbeatTimer;
    private readonly DispatcherTimer _conversationTimer;
    private readonly List<Dictionary<string, string>> _chatHistory = new();
    private readonly List<(string Name, string Content)> _syncedSkills = new();
    private readonly List<ChatAttachment> _attachments = new();
    private readonly HashSet<string> _activeMcpOperations = new(StringComparer.Ordinal);
    private readonly HashSet<string> _shownUndoRecords = new(StringComparer.Ordinal);
    private string _activeMcpOperationId = "";
    private string _activeMcpCancelState = "";
    private InlineConfirmation? _activeMcpConfirmation;
    private string _baseUrl = "";
    private string _token = "";
    private string _arcpyPython = "";
    private string _providerId = "";
    private string _providerLabel = "模型未配置";
    private string _agentId = "";
    private string _sessionId = "";
    private string _sharedSessionId = "";
    private string _projectName = "";
    private string _mapName = "";
    private string _spatialReference = "";
    private string _extent = "";
    private string[] _layers = Array.Empty<string>();
    private string[] _featureLayers = Array.Empty<string>();
    private string[] _pointLayers = Array.Empty<string>();
    private Dictionary<string, string[]> _featureLayerFields = new(StringComparer.OrdinalIgnoreCase);
    private string[] _layerDetails = Array.Empty<string>();
    private string[] _layoutNames = Array.Empty<string>();
    private string[] _mapNames = Array.Empty<string>();
    private string[] _bookmarks = Array.Empty<string>();
    private Dictionary<string, string[]> _layoutTextElements = new(StringComparer.OrdinalIgnoreCase);
    private double _scale;
    private Process? _scriptProcess;
    private string _activeSharedScriptId = "";
    private string _activeSharedTaskId = "";
    private readonly ConcurrentQueue<string> _scriptOutputQueue = new();
    private int _scriptQueuedLineCount;
    private DispatcherTimer? _scriptOutputTimer;
    private bool _scriptOutputFlushInProgress;
    private bool _scriptCancellationRequested;
    private CancellationTokenSource? _requestCts;
    private bool _busy;
    private bool _contextSyncInProgress;
    private bool _heartbeatInProgress;
    private bool _conversationSyncInProgress;
    private string _contextDetailProject = "";
    private string _layoutMetadataProject = "";
    private DateTime _lastContextDetailRefresh = DateTime.MinValue;
    private DateTime _lastLayoutMetadataRefresh = DateTime.MinValue;
    private bool _useKnowledge;
    private bool _desktopConfigLoaded;
    private bool _externalMode;
    private bool _reconnecting;
    private Point _layerDragStart;

    public XiaoYuPaneView()
    {
        InitializeComponent();
        ActiveView = this;
        ModelBox.SelectedValuePath = "Tag";
        _timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(5) };
        _timer.Tick += async (_, _) =>
        {
            if (_busy || _contextSyncInProgress) return;
            try { await SyncContext(); }
            catch (Exception ex) { ConnectionText.Text = "工程上下文同步失败：" + ex.Message; }
        };
        _heartbeatTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
        _heartbeatTimer.Tick += async (_, _) => await SendHeartbeat();
        _conversationTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
        _conversationTimer.Tick += async (_, _) =>
        {
            try { await SyncSharedConversation(); }
            catch (Exception ex) { ConnectionText.Text = "对话同步暂时不可用：" + ex.Message; }
        };
        Loaded += async (_, _) =>
        {
            await LoadBridgeConfig();
            _heartbeatTimer.Start();
            await LoadDesktopConfig();
            await SyncSkillsFromDesktop();
            if (!await RestoreLatestSession()) await CreateSession();
            await SyncContext();
            if (MessageStack.Children.Count == 0) AddWelcome();
            await RestoreUndoEntry();
            _timer.Start();
            _conversationTimer.Start();
        };
        Unloaded += (_, _) => { _timer.Stop(); _heartbeatTimer.Stop(); _conversationTimer.Stop(); };
    }

    private async Task SendHeartbeat()
    {
        if (_heartbeatInProgress || !await EnsureBridge()) return;
        _heartbeatInProgress = true;
        try
        {
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(2));
            using var request = Authorized(HttpMethod.Post, "/api/v1/heartbeat");
            request.Content = new StringContent("{}", Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request, timeout.Token);
            response.EnsureSuccessStatusCode();
            await CheckMcpOperationControl();
            if (ConnectionText.Text.Contains("断开") || ConnectionText.Text.Contains("失败"))
                ConnectionText.Text = "桌面端桥接已连接 · Pro 心跳正常";
        }
        catch
        {
            _baseUrl = "";
            _token = "";
            await LoadBridgeConfig();
            ConnectionText.Text = "桌面端连接中断，正在尝试自动重连…";
        }
        finally { _heartbeatInProgress = false; }
    }

    private async Task CheckMcpOperationControl()
    {
        var operationId = _activeMcpOperationId;
        if (string.IsNullOrWhiteSpace(operationId) || !await EnsureBridge()) return;
        try
        {
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(2));
            using var request = Authorized(HttpMethod.Get, "/api/v1/mcp-operations/" + Uri.EscapeDataString(operationId));
            using var response = await Client.SendAsync(request, timeout.Token);
            if (!response.IsSuccessStatusCode) return;
            using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var root = document.RootElement;
            var state = root.TryGetProperty("state", out var stateValue) ? stateValue.GetString() ?? "" : "";
            var cancelRequested = root.TryGetProperty("cancel_requested", out var cancelValue) && cancelValue.ValueKind == JsonValueKind.True;
            var awaitingConfirmation = state is "queued" or "received" or "awaiting_confirmation";
            var expired = awaitingConfirmation && root.TryGetProperty("expires_at", out var expiresValue) && expiresValue.TryGetDouble(out var expiresAt) && expiresAt <= DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000d;
            if (cancelRequested || state is "cancelled" or "expired" || expired)
            {
                _activeMcpCancelState = expired ? "expired" : state;
                _activeMcpConfirmation?.Cancel();
                _requestCts?.Cancel();
            }
        }
        catch { }
    }

    private async Task LoadBridgeConfig()
    {
        try
        {
            var path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "XiaoYuGIS", "bridge.json");
            using var config = JsonDocument.Parse(await File.ReadAllTextAsync(path));
            _baseUrl = config.RootElement.GetProperty("url").GetString() ?? "";
            _token = config.RootElement.GetProperty("token").GetString() ?? "";
            _arcpyPython = config.RootElement.TryGetProperty("arcpy_python", out var p) ? p.GetString() ?? "" : "";
        }
        catch { _baseUrl = ""; _token = ""; }
    }

    private HttpRequestMessage Authorized(HttpMethod method, string route)
    {
        var request = new HttpRequestMessage(method, _baseUrl + route);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _token);
        return request;
    }

    private async Task<bool> EnsureBridge()
    {
        if (string.IsNullOrWhiteSpace(_baseUrl) || string.IsNullOrWhiteSpace(_token)) await LoadBridgeConfig();
        if (!string.IsNullOrWhiteSpace(_baseUrl) && !string.IsNullOrWhiteSpace(_token)) return true;
        ConnectionText.Text = "请先在小鱼智能桌面端启动 GIS 插件桥接服务。";
        return false;
    }

    private async Task LoadDesktopConfig()
    {
        if (!await EnsureBridge()) { AddStandaloneModelOption(); return; }
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/config");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            _sharedSessionId = data.RootElement.TryGetProperty("active_conversation_id", out var active) ? active.GetString() ?? "" : "";
            _agentId = data.RootElement.TryGetProperty("active_agent_id", out var activeAgent) ? activeAgent.GetString() ?? "" : "";
            ModelBox.Items.Clear();
            foreach (var provider in data.RootElement.GetProperty("providers").EnumerateArray())
            {
                var id = provider.GetProperty("id").ToString();
                var name = provider.GetProperty("name").GetString() ?? "模型";
                var model = provider.GetProperty("model").GetString() ?? "";
                var item = new ComboBoxItem { Tag = id, Content = $"{name} · {model}" };
                ModelBox.Items.Add(item);
                if (provider.GetProperty("is_default").GetBoolean()) ModelBox.SelectedItem = item;
            }
            if (ModelBox.SelectedIndex < 0 && ModelBox.Items.Count > 0) ModelBox.SelectedIndex = 0;
            AddStandaloneModelOption(false);
            _desktopConfigLoaded = true;
        }
        catch (Exception ex) { ConnectionText.Text = "读取桌面配置失败：" + ex.Message; AddStandaloneModelOption(); }
    }

    private void AddStandaloneModelOption(bool selectWhenOnly = true)
    {
        for (var i = ModelBox.Items.Count - 1; i >= 0; i--)
            if (ModelBox.Items[i] is ComboBoxItem existing && existing.Tag?.ToString() == "__standalone__") ModelBox.Items.RemoveAt(i);
        var settings = StandaloneAiSettings.Load();
        var configured = !string.IsNullOrWhiteSpace(settings.Model) && !string.IsNullOrWhiteSpace(settings.ApiKey);
        var item = new ComboBoxItem { Tag = "__standalone__", Content = configured ? $"本机 · {settings.Model}" : "本机模型未配置" };
        ModelBox.Items.Add(item);
        if (selectWhenOnly && ModelBox.Items.Count == 1) ModelBox.SelectedItem = item;
        if (ModelBox.SelectedIndex < 0) ModelBox.SelectedItem = item;
    }

    private async Task<string> RequestStandaloneAi(string prompt, List<Dictionary<string, string>>? attachments = null)
    {
        var settings = StandaloneAiSettings.Load();
        if (string.IsNullOrWhiteSpace(settings.ApiKey) || string.IsNullOrWhiteSpace(settings.Model))
            throw new InvalidOperationException("请先在插件设置中配置 OpenAI 兼容接口、模型和密钥。");
        var baseUrl = settings.BaseUrl.TrimEnd('/');
        var endpoint = baseUrl.EndsWith("/chat/completions", StringComparison.OrdinalIgnoreCase) ? baseUrl : baseUrl + "/chat/completions";
        var messages = new List<object> { new { role = "system", content = "你是 ArcGIS Pro 中的小鱼智能 GIS 助手。结合当前工程上下文回答；不要声称未执行的地理处理已完成。" } };
        foreach (var item in _chatHistory.TakeLast(20)) messages.Add(new { role = item["role"], content = item["content"] });
        var attachmentContent = new List<object> { new { type = "text", text = $"当前工程：{_projectName}；地图：{_mapName}；坐标系：{_spatialReference}；图层：{string.Join("、", _layerDetails)}\n\n用户需求：{prompt}" } };
        foreach (var attachment in attachments ?? new List<Dictionary<string, string>>())
        {
            if (attachment.GetValueOrDefault("kind") == "image" && !string.IsNullOrEmpty(attachment.GetValueOrDefault("data_base64")))
                attachmentContent.Add(new { type = "image_url", image_url = new { url = $"data:{attachment.GetValueOrDefault("media_type")};base64,{attachment.GetValueOrDefault("data_base64")}" } });
            else
                attachmentContent.Add(new { type = "text", text = $"\n附件：{attachment.GetValueOrDefault("name")}（{attachment.GetValueOrDefault("kind")}）\n{attachment.GetValueOrDefault("path")}\n{attachment.GetValueOrDefault("content")}" });
        }
        messages.Add(new { role = "user", content = attachmentContent });
        using var request = new HttpRequestMessage(HttpMethod.Post, endpoint);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", settings.ApiKey);
        request.Content = new StringContent(JsonSerializer.Serialize(new { model = settings.Model, messages, stream = false }), Encoding.UTF8, "application/json");
        using var response = await Client.SendAsync(request, _requestCts?.Token ?? CancellationToken.None);
        var text = await response.Content.ReadAsStringAsync();
        using var data = JsonDocument.Parse(text);
        if (!response.IsSuccessStatusCode) throw new InvalidOperationException($"本机模型请求失败（HTTP {(int)response.StatusCode}）：{text[..Math.Min(text.Length, 400)]}");
        var answer = data.RootElement.GetProperty("choices")[0].GetProperty("message").GetProperty("content").GetString();
        return answer ?? "模型没有返回文本。";
    }

    private void ShowPluginSettings()
    {
        var saved = StandaloneAiSettings.Load();
        var url = new TextBox { Text = saved.BaseUrl, Margin = new Thickness(0, 3, 0, 9), MinWidth = 380 };
        var model = new TextBox { Text = saved.Model, Margin = new Thickness(0, 3, 0, 9), MinWidth = 380 };
        var key = new PasswordBox { Password = saved.ApiKey, Margin = new Thickness(0, 3, 0, 9), MinWidth = 380 };
        var status = new TextBlock { Text = "密钥通过 Windows 用户数据保护加密后保存在本机。", Foreground = new SolidColorBrush(Color.FromRgb(110, 128, 150)), Margin = new Thickness(0, 4, 0, 8), TextWrapping = TextWrapping.Wrap };
        var panel = new StackPanel { Margin = new Thickness(18) };
        panel.Children.Add(new TextBlock { Text = "OpenAI 兼容接口地址" }); panel.Children.Add(url);
        panel.Children.Add(new TextBlock { Text = "模型标识" }); panel.Children.Add(model);
        panel.Children.Add(new TextBlock { Text = "API 密钥" }); panel.Children.Add(key);
        panel.Children.Add(status);
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        var test = new Button { Content = "测试连接", Margin = new Thickness(0, 0, 8, 0), Padding = new Thickness(11, 6, 11, 6) };
        var save = new Button { Content = "保存配置", IsDefault = true, Padding = new Thickness(11, 6, 11, 6) };
        buttons.Children.Add(test); buttons.Children.Add(save); panel.Children.Add(buttons);
        var window = new Window { Title = "小鱼智能 · 插件模型设置", Content = panel, SizeToContent = SizeToContent.WidthAndHeight, WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = Application.Current.MainWindow, ResizeMode = ResizeMode.NoResize };
        save.Click += (_, _) =>
        {
            if (string.IsNullOrWhiteSpace(model.Text) || string.IsNullOrWhiteSpace(key.Password)) { status.Text = "模型和 API 密钥不能为空。"; return; }
            try
            {
                StandaloneAiSettings.Save(url.Text, model.Text.Trim(), key.Password);
                window.DialogResult = true;
            }
            catch (Exception ex) { status.Text = "保存失败：" + ex.Message; }
        };
        test.Click += async (_, _) =>
        {
            try
            {
                if (string.IsNullOrWhiteSpace(model.Text) || string.IsNullOrWhiteSpace(key.Password)) { status.Text = "请先填写模型和 API 密钥。"; return; }
                StandaloneAiSettings.Save(url.Text, model.Text.Trim(), key.Password);
                status.Text = "正在测试…";
                _ = await RequestStandaloneAi("请只回复：连接成功");
                status.Text = "连接成功，模型已返回响应。";
            }
            catch (Exception ex) { status.Text = "连接失败：" + ex.Message; }
        };
        window.ShowDialog();
        if (window.DialogResult == true) _ = LoadDesktopConfig();
    }

    private async Task CreateSession(string title = "ArcGIS Pro 新对话")
    {
        if (!await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Post, "/api/v1/sessions");
            request.Content = new StringContent(JsonSerializer.Serialize(new { title }), Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var result = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            _sessionId = result.RootElement.GetProperty("id").GetString() ?? "";
        }
        catch (Exception ex) { ConnectionText.Text = "无法创建共享会话：" + ex.Message; }
    }

    private async Task<bool> RestoreLatestSession()
    {
        if (!await EnsureBridge()) return false;
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/sessions");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var allSessions = data.RootElement.GetProperty("sessions").EnumerateArray().ToArray();
            var shared = allSessions.FirstOrDefault(item => item.GetProperty("id").GetString() == _sharedSessionId);
            if (shared.ValueKind == JsonValueKind.Object)
            {
                await OpenSession(shared.GetProperty("id").GetString() ?? "", shared.GetProperty("title").GetString() ?? "共享对话");
                return true;
            }
            var sessions = allSessions
                .Where(item => (item.GetProperty("title").GetString() ?? "").StartsWith("ArcGIS Pro", StringComparison.Ordinal))
                .ToArray();
            if (sessions.Length == 0) return false;
            var latest = sessions[0];
            var id = latest.GetProperty("id").GetString() ?? "";
            var title = latest.GetProperty("title").GetString() ?? "ArcGIS Pro 对话";
            if (string.IsNullOrWhiteSpace(id)) return false;
            await OpenSession(id, title);
            return true;
        }
        catch { return false; }
    }

    private async Task SyncSkillsFromDesktop()
    {
        if (!await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/skills");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            _syncedSkills.Clear();
            foreach (var skill in data.RootElement.GetProperty("skills").EnumerateArray())
            {
                var name = skill.GetProperty("name").GetString() ?? "GIS 技能";
                var content = skill.GetProperty("content").GetString() ?? "";
                if (!string.IsNullOrWhiteSpace(content)) _syncedSkills.Add((name, content));
            }
            ConnectionText.Text = $"桌面端已连接 · 已同步 {_syncedSkills.Count} 个技能";
        }
        catch (Exception ex) { ConnectionText.Text = "Skills 同步失败：" + ex.Message; }
    }

    private async Task SaveSessionMessage(string role, string content)
    {
        if (string.IsNullOrEmpty(_sessionId) || !await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Post, "/api/v1/messages");
            request.Content = new StringContent(JsonSerializer.Serialize(new { session_id = _sessionId, role, content }), Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
        }
        catch { ConnectionText.Text = "会话同步暂时不可用，当前工程内的操作仍可继续。"; }
    }

    private async Task<string> StartRemoteTask(string name, string input)
    {
        if (!await EnsureBridge()) return "";
        try
        {
            using var request = Authorized(HttpMethod.Post, "/api/v1/tasks");
            request.Content = new StringContent(JsonSerializer.Serialize(new { name, input_summary = input }), Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            return data.RootElement.GetProperty("id").GetString() ?? "";
        }
        catch { return ""; }
    }

    private async Task UpdateRemoteTaskProgress(string id, int? progress, string message, string output = "", string[]? resultLayers = null, JsonElement? workflowPlan = null, int? currentStep = null, object? stepResults = null)
    {
        if (string.IsNullOrEmpty(id) || !await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Post, $"/api/v1/tasks/{Uri.EscapeDataString(id)}/progress");
            request.Content = new StringContent(JsonSerializer.Serialize(new { progress, message, output_path = output, result_layers = resultLayers, workflow_plan = workflowPlan, current_step = currentStep, step_results = stepResults }), Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
        }
        catch { }
    }

    private async Task FinishRemoteTask(string id, bool success, string result, string output = "", string error = "", string mcpOperationId = "", string stateOverride = "", string[]? resultLayers = null, double? elapsedSeconds = null, JsonElement? workflowPlan = null, int? currentStep = null, object? stepResults = null)
    {
        if (string.IsNullOrEmpty(id) || !await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Post, $"/api/v1/tasks/{Uri.EscapeDataString(id)}/finish");
            request.Content = new StringContent(JsonSerializer.Serialize(new { state = string.IsNullOrWhiteSpace(stateOverride) ? success ? "成功" : "失败" : stateOverride, result, output_path = output, error, mcp_operation_id = mcpOperationId, result_layers = resultLayers, progress = success ? 100 : (int?)null, progress_message = success ? "任务完成" : "任务已结束", elapsed_seconds = elapsedSeconds, workflow_plan = workflowPlan, current_step = currentStep, step_results = stepResults }), Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
        }
        catch { }
    }

    private async Task SyncContext(bool refreshDetails = false)
    {
        if (_contextSyncInProgress) return;
        _contextSyncInProgress = true;
        try
        {
            var info = await QueuedTask.Run(() =>
            {
                var mapView = MapView.Active;
                var map = mapView?.Map;
                var projectName = Project.Current?.Name ?? "未命名工程";
                var mapName = map?.Name ?? "无活动地图";
                var now = DateTime.UtcNow;
                var refreshLayerDetails = refreshDetails
                    || !string.Equals(projectName, _contextDetailProject, StringComparison.OrdinalIgnoreCase)
                    || !string.Equals(mapName, _mapName, StringComparison.OrdinalIgnoreCase)
                    || now - _lastContextDetailRefresh > TimeSpan.FromMinutes(1);
                var refreshLayoutMetadata = refreshDetails || !string.Equals(projectName, _layoutMetadataProject, StringComparison.OrdinalIgnoreCase)
                    || now - _lastLayoutMetadataRefresh > TimeSpan.FromMinutes(5);
                var mapLayers = map?.GetLayersAsFlattenedList().ToArray() ?? Array.Empty<Layer>();
                var layerNames = mapLayers.Select(layer => layer.Name).ToArray();
                refreshLayerDetails |= !layerNames.SequenceEqual(_layers, StringComparer.OrdinalIgnoreCase);
                string DescribeLayer(Layer layer)
                {
                    var visibility = layer.IsVisible ? "可见" : "隐藏";
                    if (layer is not FeatureLayer feature)
                        return $"{layer.Name} · {layer.GetType().Name} · {visibility}";
                    var geometry = feature.ShapeType switch
                    {
                        ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolygon => "面要素",
                        ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolyline => "线要素",
                        ArcGIS.Core.CIM.esriGeometryType.esriGeometryPoint or ArcGIS.Core.CIM.esriGeometryType.esriGeometryMultipoint => "点要素",
                        _ => "要素"
                    };
                    var spatialReference = feature.GetSpatialReference()?.Name ?? "未知坐标系";
                    string fieldSummary;
                    try
                    {
                        using var featureClass = feature.GetFeatureClass();
                        using var definition = featureClass?.GetDefinition();
                        fieldSummary = string.Join("、", definition?.GetFields().Select(field => field.Name).Take(40) ?? Enumerable.Empty<string>());
                    }
                    catch { fieldSummary = "字段暂不可读"; }
                    return $"{layer.Name} · {geometry} · {spatialReference} · {visibility} · 字段：{fieldSummary}";
                }
                return new
                {
                    Project = projectName,
                    Map = mapName,
                    SpatialReference = map?.SpatialReference?.Name ?? "未知",
                    Scale = mapView?.Camera?.Scale ?? 0,
                    Extent = mapView?.Extent,
                    Layers = layerNames,
                    FeatureLayers = mapLayers.OfType<FeatureLayer>().Select(layer => layer.Name).ToArray(),
                    PointLayers = mapLayers.OfType<FeatureLayer>().Where(layer => layer.ShapeType is ArcGIS.Core.CIM.esriGeometryType.esriGeometryPoint or ArcGIS.Core.CIM.esriGeometryType.esriGeometryMultipoint).Select(layer => layer.Name).ToArray(),
                    // Pro 允许重名图层。按名称聚合，并只暴露这些同名图层共有的字段，避免上下文同步因重复键中断。
                    FeatureLayerFields = mapLayers.OfType<FeatureLayer>().GroupBy(layer => layer.Name, StringComparer.OrdinalIgnoreCase).ToDictionary(group => group.Key, group =>
                    {
                        var fieldSets = group.Select(layer =>
                        {
                            try
                            {
                                using var featureClass = layer.GetFeatureClass();
                                using var definition = featureClass?.GetDefinition();
                                return new HashSet<string>(definition?.GetFields().Select(field => field.Name) ?? Enumerable.Empty<string>(), StringComparer.OrdinalIgnoreCase);
                            }
                            catch { return new HashSet<string>(StringComparer.OrdinalIgnoreCase); }
                        }).ToArray();
                        if (fieldSets.Length == 0) return Array.Empty<string>();
                        var common = new HashSet<string>(fieldSets[0], StringComparer.OrdinalIgnoreCase);
                        foreach (var fields in fieldSets.Skip(1)) common.IntersectWith(fields);
                        return common.OrderBy(name => name, StringComparer.OrdinalIgnoreCase).ToArray();
                    }, StringComparer.OrdinalIgnoreCase),
                    LayerDetails = refreshLayerDetails ? mapLayers.Select(DescribeLayer).ToArray() : _layerDetails,
                    RefreshLayerDetails = refreshLayerDetails,
                    Layouts = refreshLayoutMetadata ? Project.Current?.GetItems<LayoutProjectItem>().Select(item => item.Name).ToArray() ?? Array.Empty<string>() : _layoutNames,
                    Maps = Project.Current?.GetItems<MapProjectItem>().Select(item => item.Name).Distinct(StringComparer.OrdinalIgnoreCase).ToArray() ?? Array.Empty<string>(),
                    Bookmarks = map?.GetBookmarks().Select(bookmark => bookmark.Name).ToArray() ?? Array.Empty<string>(),
                    LayoutTextElements = refreshLayoutMetadata ? Project.Current?.GetItems<LayoutProjectItem>().GroupBy(item => item.Name, StringComparer.OrdinalIgnoreCase).ToDictionary(group => group.Key, group =>
                    {
                        try { return group.First().GetLayout().Elements.OfType<TextElement>().Select(element => element.Name).Where(name => !string.IsNullOrWhiteSpace(name)).ToArray(); }
                        catch { return Array.Empty<string>(); }
                    }, StringComparer.OrdinalIgnoreCase) ?? new Dictionary<string, string[]>() : _layoutTextElements,
                    RefreshLayoutMetadata = refreshLayoutMetadata
                };
            });
            _projectName = info.Project;
            _mapName = info.Map;
            _spatialReference = info.SpatialReference;
            _scale = info.Scale;
            _layers = info.Layers;
            _featureLayers = info.FeatureLayers;
            _pointLayers = info.PointLayers;
            _featureLayerFields = info.FeatureLayerFields;
            _layerDetails = info.LayerDetails;
            _layoutNames = info.Layouts;
            _mapNames = info.Maps;
            _bookmarks = info.Bookmarks;
            _layoutTextElements = info.LayoutTextElements;
            if (info.RefreshLayerDetails)
            {
                _contextDetailProject = info.Project;
                _lastContextDetailRefresh = DateTime.UtcNow;
            }
            if (info.RefreshLayoutMetadata)
            {
                _layoutMetadataProject = info.Project;
                _lastLayoutMetadataRefresh = DateTime.UtcNow;
            }
            _extent = info.Extent == null ? "" : $"{info.Extent.XMin:R},{info.Extent.YMin:R},{info.Extent.XMax:R},{info.Extent.YMax:R}";
            ProjectText.Text = _projectName;
            MapText.Text = $"当前地图：{_mapName}    坐标系：{_spatialReference}    比例尺：{(_scale > 0 ? $"1:{_scale:N0}" : "—")}";
            LayersList.ItemsSource = _layerDetails;
            ContextSummary.Text = $"  · {_layers.Length} 个图层";
            InputContextText.Text = $"{_layers.Length} 个图层 · {_providerLabel}";
            if (!await EnsureBridge()) return;
            var body = JsonSerializer.Serialize(new { project = _projectName, map = _mapName, maps = _mapNames, point_layers = _pointLayers, spatial_reference = _spatialReference, scale = _scale, extent = _extent, layers = _layers, layer_details = _layerDetails, layer_fields = _featureLayerFields, layouts = _layoutNames, bookmarks = _bookmarks, layout_text_elements = _layoutTextElements, pro_version = "3.4" });
            using var request = Authorized(HttpMethod.Post, "/api/v1/context");
            request.Content = new StringContent(body, Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            ConnectionText.Text = "桌面端已连接 · 工程上下文同步中";
            if (!_desktopConfigLoaded) await LoadDesktopConfig();
            if (!_busy) await ProcessCommands();
        }
        catch (Exception ex)
        {
            ConnectionText.Text = "工程同步失败：" + ex.Message;
            if (ex is HttpRequestException or TaskCanceledException)
            {
                _baseUrl = "";
                _token = "";
                await LoadBridgeConfig();
            }
        }
        finally { _contextSyncInProgress = false; }
    }

    private async void Reconnect_Click(object sender, RoutedEventArgs e)
    {
        if (_reconnecting) return;
        _reconnecting = true;
        ReconnectButton.IsEnabled = false;
        ReconnectButton.Content = "…";
        ConnectionText.Text = "正在重新读取桌面端连接配置并连接…";
        try
        {
            _baseUrl = "";
            _token = "";
            await LoadBridgeConfig();
            if (!await EnsureBridge())
            {
                ConnectionText.Text = "未找到桌面桥接配置。请先在桌面端“设置 → 助手接入”启动桥接服务。";
                return;
            }
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(8));
            using var request = Authorized(HttpMethod.Get, "/api/v1/config");
            using var response = await Client.SendAsync(request, timeout.Token);
            response.EnsureSuccessStatusCode();
            await LoadDesktopConfig();
            await SyncSkillsFromDesktop();
            await SyncContext();
            await SyncSharedConversation();
            ConnectionText.Text = $"桌面端已重新连接 · {_layers.Length} 个图层 · 对话与技能同步已恢复";
        }
        catch (Exception ex)
        {
            _baseUrl = "";
            _token = "";
            await LoadBridgeConfig();
            ConnectionText.Text = "重新连接失败：" + ex.Message + "。请确认桌面端“设置 → 助手接入”中的桥接服务正在运行后重试。";
        }
        finally
        {
            _reconnecting = false;
            ReconnectButton.Content = "⟳";
            ReconnectButton.IsEnabled = true;
        }
    }

    private async Task SyncSharedConversation()
    {
        if (_conversationSyncInProgress || string.IsNullOrWhiteSpace(_sessionId) || !await EnsureBridge()) return;
        _conversationSyncInProgress = true;
        try
        {
            using var configRequest = Authorized(HttpMethod.Get, "/api/v1/config");
            using var configResponse = await Client.SendAsync(configRequest);
            configResponse.EnsureSuccessStatusCode();
            using var config = JsonDocument.Parse(await configResponse.Content.ReadAsStringAsync());
            var activeId = config.RootElement.TryGetProperty("active_conversation_id", out var active) ? active.GetString() ?? "" : "";
            if (!string.IsNullOrWhiteSpace(activeId) && activeId != _sessionId)
            {
                if (_busy) return;
                using var sessionsRequest = Authorized(HttpMethod.Get, "/api/v1/sessions");
                using var sessionsResponse = await Client.SendAsync(sessionsRequest);
                sessionsResponse.EnsureSuccessStatusCode();
                using var sessions = JsonDocument.Parse(await sessionsResponse.Content.ReadAsStringAsync());
                var match = sessions.RootElement.GetProperty("sessions").EnumerateArray().FirstOrDefault(item => item.GetProperty("id").GetString() == activeId);
                if (match.ValueKind == JsonValueKind.Object)
                {
                    _sharedSessionId = activeId;
                    await OpenSession(activeId, match.GetProperty("title").GetString() ?? "共享对话");
                }
                return;
            }
            using var messagesRequest = Authorized(HttpMethod.Get, "/api/v1/sessions/" + Uri.EscapeDataString(_sessionId));
            using var messagesResponse = await Client.SendAsync(messagesRequest);
            messagesResponse.EnsureSuccessStatusCode();
            using var messagesData = JsonDocument.Parse(await messagesResponse.Content.ReadAsStringAsync());
            var messages = messagesData.RootElement.GetProperty("messages").EnumerateArray().ToArray();
            if (messages.Length < _chatHistory.Count) return;
            for (var index = _chatHistory.Count; index < messages.Length; index++)
            {
                var role = messages[index].GetProperty("role").GetString() ?? "assistant";
                var content = messages[index].GetProperty("content").GetString() ?? "";
                _chatHistory.Add(new Dictionary<string, string> { ["role"] = role, ["content"] = content });
                AddMessage(role == "user" ? "你" : "小鱼智能", content, role == "user");
            }
        }
        catch { }
        finally { _conversationSyncInProgress = false; }
    }

    private async Task ProcessCommands()
    {
        using var poll = Authorized(HttpMethod.Get, "/api/v1/commands");
        using var response = await Client.SendAsync(poll);
        response.EnsureSuccessStatusCode();
        using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        foreach (var command in data.RootElement.GetProperty("commands").EnumerateArray())
        {
            var id = command.GetProperty("id").GetString() ?? "";
            var kind = command.GetProperty("kind").GetString() ?? "";
            if (kind == "zoom_to_layer")
            {
                var payload = command.TryGetProperty("payload", out var zoomPayload) && zoomPayload.ValueKind == JsonValueKind.Object ? zoomPayload : default;
                var layerName = payload.ValueKind == JsonValueKind.Object && payload.TryGetProperty("layer_name", out var zoomName) ? zoomName.GetString() ?? "" : "";
                var ok = await ZoomToLayerByName(layerName);
                using var zoomAck = Authorized(HttpMethod.Post, "/api/v1/command-result");
                zoomAck.Content = new StringContent(JsonSerializer.Serialize(new { id, state = ok ? "ok" : "failed", message = ok ? $"已缩放到图层：{layerName}" : $"当前 ArcGIS Pro 地图中找不到图层：{layerName}" }), Encoding.UTF8, "application/json");
                using var zoomResult = await Client.SendAsync(zoomAck);
                zoomResult.EnsureSuccessStatusCode();
                continue;
            }
            if (kind == "resume_gis_workflow")
            {
                var payload = command.TryGetProperty("payload", out var resumePayload) && resumePayload.ValueKind == JsonValueKind.Object ? resumePayload : default;
                var taskId = payload.ValueKind == JsonValueKind.Object && payload.TryGetProperty("task_id", out var resumeId) ? resumeId.GetString() ?? "" : "";
                var resumed = await ResumeWorkflowTask(taskId);
                using var resumeAck = Authorized(HttpMethod.Post, "/api/v1/command-result");
                resumeAck.Content = new StringContent(JsonSerializer.Serialize(new { id, state = resumed.Ok ? "ok" : "failed", message = resumed.Message }), Encoding.UTF8, "application/json");
                using var resumeResult = await Client.SendAsync(resumeAck);
                resumeResult.EnsureSuccessStatusCode();
                continue;
            }
            if (kind == "mcp_operation")
            {
                var payload = command.TryGetProperty("payload", out var payloadValue) && payloadValue.ValueKind == JsonValueKind.Object ? payloadValue : default;
                await HandleMcpOperation(payload);
                using var operationAck = Authorized(HttpMethod.Post, "/api/v1/command-result");
                operationAck.Content = new StringContent(JsonSerializer.Serialize(new { id, state = "ok", message = "Pro 操作已提交处理" }), Encoding.UTF8, "application/json");
                using var operationResult = await Client.SendAsync(operationAck);
                operationResult.EnsureSuccessStatusCode();
                continue;
            }
            var message = kind == "ping" ? "ArcGIS Pro 加载项已响应，双向连接正常。" : "已收到桌面端命令：" + kind;
            using var ack = Authorized(HttpMethod.Post, "/api/v1/command-result");
            ack.Content = new StringContent(JsonSerializer.Serialize(new { id, state = "ok", message }), Encoding.UTF8, "application/json");
            using var result = await Client.SendAsync(ack);
            result.EnsureSuccessStatusCode();
            if (kind == "ping") ConnectionText.Text = message;
        }
        using var claim = Authorized(HttpMethod.Post, "/api/v1/mcp-operations/claim");
        claim.Content = new StringContent("{}", Encoding.UTF8, "application/json");
        using var claimResponse = await Client.SendAsync(claim);
        claimResponse.EnsureSuccessStatusCode();
        using var claimData = JsonDocument.Parse(await claimResponse.Content.ReadAsStringAsync());
        foreach (var payload in claimData.RootElement.GetProperty("operations").EnumerateArray())
        {
            var operationId = payload.TryGetProperty("mcp_operation_id", out var operationValue) ? operationValue.GetString() ?? "" : "";
            if (!string.IsNullOrWhiteSpace(operationId) && _activeMcpOperations.Contains(operationId)) continue;
            await HandleMcpOperation(payload);
        }
    }

    private async Task<bool> ZoomToLayerByName(string layerName)
    {
        if (string.IsNullOrWhiteSpace(layerName)) return false;
        var view = MapView.Active;
        if (view == null) return false;
        var layer = await FindActiveLayer(layerName);
        if (layer == null) return false;
        await view.ZoomToAsync(layer, false, TimeSpan.FromSeconds(1.2), true);
        return true;
    }

    private async Task<(bool Ok, string Message)> ResumeWorkflowTask(string taskId)
    {
        if (string.IsNullOrWhiteSpace(taskId)) return (false, "继续工作流失败：任务编号为空。");
        if (_busy) return (false, "ArcGIS Pro 正在执行其他任务，请稍后继续。");
        _busy = true;
        _requestCts = new CancellationTokenSource();
        SendButton.Visibility = Visibility.Collapsed;
        StopButton.Visibility = Visibility.Visible;
        try
        {
            using var request = Authorized(HttpMethod.Post, $"/api/v1/tasks/{Uri.EscapeDataString(taskId)}/resume");
            request.Content = new StringContent("{}", Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            if (!response.IsSuccessStatusCode || !data.RootElement.TryGetProperty("accepted", out var accepted) || !accepted.GetBoolean())
                return (false, data.RootElement.TryGetProperty("message", out var reason) ? reason.GetString() ?? "该工作流当前不能继续。" : "该工作流当前不能继续。");
            var storedPlan = data.RootElement.GetProperty("plan");
            var steps = storedPlan.GetProperty("steps").Clone();
            var normalizedPlan = JsonSerializer.SerializeToElement(new
            {
                summary = storedPlan.TryGetProperty("summary", out var summary) ? summary.GetString() ?? "GIS 分阶段工作流" : "GIS 分阶段工作流",
                workflow_steps = steps
            });
            var index = data.RootElement.GetProperty("current_step").GetInt32();
            var prior = data.RootElement.TryGetProperty("step_results", out var resultArray)
                ? resultArray.EnumerateArray().Select(item => item.Clone()).ToList()
                : new List<JsonElement>();
            prior = prior.Where(item => item.TryGetProperty("index", out var stepIndex) && stepIndex.GetInt32() < index).ToList();
            var executed = await TryExecutePlannedWorkflow(normalizedPlan, taskId, index, prior);
            return executed ? (true, "ArcGIS Pro 已开始从失败步骤继续工作流。") : (false, "保存的工作流计划无法识别。");
        }
        catch (Exception ex) { return (false, "继续工作流失败：" + ex.Message); }
        finally
        {
            _busy = false;
            _requestCts?.Dispose();
            _requestCts = null;
            SendButton.Visibility = Visibility.Visible;
            StopButton.Visibility = Visibility.Collapsed;
        }
    }

    private async Task HandleMcpOperation(JsonElement payload)
    {
        var operationId = payload.TryGetProperty("mcp_operation_id", out var operationValue) ? operationValue.GetString() ?? "" : "";
        var taskId = payload.TryGetProperty("task_id", out var taskValue) ? taskValue.GetString() ?? "" : "";
        if (string.IsNullOrWhiteSpace(operationId) || !_activeMcpOperations.Add(operationId)) return;
        _activeMcpOperationId = operationId;
        _busy = true;
        _requestCts = new CancellationTokenSource();
        SendButton.Visibility = Visibility.Collapsed;
        StopButton.Visibility = Visibility.Visible;
        try
        {
            if (!await UpdateMcpOperationState(operationId, "received", "ArcGIS Pro 已收到操作计划。"))
            {
                AddMessage("小鱼智能", "这项操作已经取消、过期或进入其他状态，因此没有执行。");
                return;
            }
            if (payload.TryGetProperty("workflow_steps", out var workflowSteps) && workflowSteps.ValueKind == JsonValueKind.Array)
            {
                if (!await UpdateMcpOperationState(operationId, "awaiting_confirmation", "分阶段工作流已提交，插件会逐步展示每一步并等待确认。")) return;
                if (!await TryExecutePlannedWorkflow(payload, taskId, operationId: operationId))
                    await FinishRemoteTask(taskId, false, "Pro 无法识别该分阶段工作流。", error: "无效的工作流计划", mcpOperationId: operationId);
                return;
            }
            if (payload.TryGetProperty("tool_id", out var toolValue) && !string.IsNullOrWhiteSpace(toolValue.GetString()))
            {
                if (!await UpdateMcpOperationState(operationId, "awaiting_confirmation", "操作计划已显示在 ArcGIS Pro 插件对话中，等待确认。")) return;
                if (!await TryExecutePlannedOperation(payload, taskId))
                    await FinishRemoteTask(taskId, false, "Pro 无法识别该地理处理计划。", error: "无效的地理处理计划", mcpOperationId: operationId);
                return;
            }
            if (payload.TryGetProperty("ui_action", out var actionValue) && actionValue.ValueKind == JsonValueKind.Object)
            {
                if (!await UpdateMcpOperationState(operationId, "awaiting_confirmation", "操作计划已显示在 ArcGIS Pro 插件对话中，等待确认。")) return;
                var actionJson = actionValue.GetRawText();
                using var actionDocument = JsonDocument.Parse(actionJson);
                if (!await TryExecuteUiAction(actionDocument.RootElement, taskId, operationId))
                    await FinishRemoteTask(taskId, false, "Pro 无法识别该界面操作。", error: "未注册的 Pro 操作", mcpOperationId: operationId);
                return;
            }
            await FinishRemoteTask(taskId, false, "MCP 操作计划格式无效。", error: "无效的 MCP 操作计划", mcpOperationId: operationId);
        }
        catch (Exception ex)
        {
            await FinishRemoteTask(taskId, false, ex.Message, error: ex.Message, mcpOperationId: operationId);
            AddMessage("小鱼智能", "外部 MCP 操作未能送达 ArcGIS Pro：" + ex.Message);
        }
        finally
        {
            _busy = false;
            _activeMcpOperations.Remove(operationId);
            if (_activeMcpOperationId == operationId) _activeMcpOperationId = "";
            _activeMcpCancelState = "";
            _activeMcpConfirmation = null;
            _requestCts?.Dispose();
            _requestCts = null;
            SendButton.Visibility = Visibility.Visible;
            StopButton.Visibility = Visibility.Collapsed;
        }
    }

    private async Task<bool> UpdateMcpOperationState(string operationId, string state, string message, string result = "", string error = "", string outputPath = "")
    {
        if (string.IsNullOrWhiteSpace(operationId)) return true;
        if (!await EnsureBridge()) return false;
        try
        {
            using var request = Authorized(HttpMethod.Post, "/api/v1/mcp-operations/state");
            request.Content = new StringContent(JsonSerializer.Serialize(new { operation_id = operationId, state, message, result, error, output_path = outputPath }), Encoding.UTF8, "application/json");
            using var response = await Client.SendAsync(request);
            if (response.IsSuccessStatusCode) return true;
            return false;
        }
        catch { return false; }
    }

    private async Task<bool> WaitForMcpConfirmation(InlineConfirmation confirmation, string operationId)
    {
        if (string.IsNullOrWhiteSpace(operationId)) return await confirmation.Decision;
        _activeMcpConfirmation = confirmation;
        try
        {
            return await confirmation.Decision.WaitAsync(_requestCts?.Token ?? CancellationToken.None);
        }
        catch (OperationCanceledException)
        {
            confirmation.Cancel();
            return false;
        }
        finally
        {
            if (ReferenceEquals(_activeMcpConfirmation, confirmation)) _activeMcpConfirmation = null;
        }
    }

    private void AddWelcome()
    {
        AddMessage("小鱼智能", "你好，我是小鱼智能 GIS 助手。\n\n我可以结合当前工程上下文回答 GIS 问题、协助规划数据处理，并在你确认后调用地理处理工具。\n\n常见任务：裁剪矢量、检查图层、生成 ArcPy 脚本、分析坐标系。", false);
    }

    private void AddMessage(string role, string text, bool user = false)
    {
        var row = new Grid { Margin = new Thickness(2, 5, 2, 5), HorizontalAlignment = HorizontalAlignment.Stretch };
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = user ? new GridLength(1, GridUnitType.Star) : GridLength.Auto });
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = user ? GridLength.Auto : new GridLength(1, GridUnitType.Star) });

        var avatar = new Border
        {
            Width = 27,
            Height = 27,
            CornerRadius = new CornerRadius(14),
            Background = user ? new SolidColorBrush(Color.FromRgb(31, 132, 242)) : new SolidColorBrush(Color.FromRgb(226, 241, 255)),
            Margin = user ? new Thickness(7, 0, 0, 0) : new Thickness(0, 0, 7, 0),
            VerticalAlignment = VerticalAlignment.Top,
            Child = user
                ? new TextBlock { Text = "你", Foreground = Brushes.White, FontWeight = FontWeights.SemiBold, FontSize = 11, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center }
                : new Image { Source = new System.Windows.Media.Imaging.BitmapImage(new Uri("pack://application:,,,/XiaoYuGIS.AddIn;component/Images/XiaoYu.png")), Stretch = Stretch.Uniform, Margin = new Thickness(3) }
        };

        var content = new StackPanel();
        if (!user)
            content.Children.Add(SelectableText("小鱼智能", 10, true, new SolidColorBrush(Color.FromRgb(31, 91, 157)), new Thickness(0, 0, 0, 4)));
        content.Children.Add(SelectableText(text, 11, false, new SolidColorBrush(Color.FromRgb(38, 52, 69)), new Thickness(0)));
        var bubble = new Border
        {
            Child = content,
            Background = user ? new SolidColorBrush(Color.FromRgb(226, 240, 255)) : Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(224, 234, 247)),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(11),
            Padding = new Thickness(10, 8, 10, 8),
            MaxWidth = 460,
            HorizontalAlignment = user ? HorizontalAlignment.Right : HorizontalAlignment.Left
        };
        Grid.SetColumn(avatar, user ? 1 : 0);
        Grid.SetColumn(bubble, user ? 0 : 1);
        row.Children.Add(avatar);
        row.Children.Add(bubble);
        MessageStack.Children.Add(row);
        ConversationScroll.ScrollToEnd();
    }

    private static TextBox SelectableText(string text, double fontSize, bool bold, Brush foreground, Thickness margin)
    {
        return new TextBox
        {
            Text = text,
            IsReadOnly = true,
            IsReadOnlyCaretVisible = false,
            AcceptsReturn = true,
            TextWrapping = TextWrapping.Wrap,
            VerticalScrollBarVisibility = ScrollBarVisibility.Disabled,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            BorderThickness = new Thickness(0),
            Background = Brushes.Transparent,
            Padding = new Thickness(0),
            Margin = margin,
            FontFamily = new FontFamily("Microsoft YaHei UI"),
            FontSize = fontSize,
            FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
            Foreground = foreground
        };
    }

    private async Task<JsonElement> SaveSharedScript(string name, string code, string? id = null)
    {
        using var request = Authorized(HttpMethod.Post, "/api/v1/scripts");
        request.Content = new StringContent(JsonSerializer.Serialize(new { id, name, code, source = "plugin" }), Encoding.UTF8, "application/json");
        using var response = await Client.SendAsync(request);
        var payload = await response.Content.ReadAsStringAsync();
        response.EnsureSuccessStatusCode();
        using var data = JsonDocument.Parse(payload);
        return data.RootElement.GetProperty("script").Clone();
    }

    private async Task<JsonElement> GetSharedScript(string id)
    {
        using var request = Authorized(HttpMethod.Get, "/api/v1/scripts/" + Uri.EscapeDataString(id));
        using var response = await Client.SendAsync(request);
        response.EnsureSuccessStatusCode();
        using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        return data.RootElement.GetProperty("script").Clone();
    }

    private async Task UpdateSharedScriptState(string id, string state, string output = "", string taskId = "", bool append = false)
    {
        if (string.IsNullOrWhiteSpace(id) || !await EnsureBridge()) return;
        using var request = Authorized(HttpMethod.Post, $"/api/v1/scripts/{Uri.EscapeDataString(id)}/state");
        request.Content = new StringContent(JsonSerializer.Serialize(new { state, output, task_id = taskId, append_output = append }), Encoding.UTF8, "application/json");
        using var response = await Client.SendAsync(request);
        response.EnsureSuccessStatusCode();
    }

    private void AddSharedScriptCard(string id, string name, string code, string explanation)
    {
        var card = new Border { Background = Brushes.White, BorderBrush = new SolidColorBrush(Color.FromRgb(199, 221, 248)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(12), Padding = new Thickness(11), Margin = new Thickness(34, 3, 4, 9) };
        var panel = new StackPanel();
        panel.Children.Add(SelectableText("Python 脚本 · 已保存为草稿", 12, true, new SolidColorBrush(Color.FromRgb(25, 87, 153)), new Thickness(0, 0, 0, 5)));
        panel.Children.Add(SelectableText(name, 11, true, new SolidColorBrush(Color.FromRgb(38, 52, 69)), new Thickness(0, 0, 0, 4)));
        if (!string.IsNullOrWhiteSpace(explanation)) panel.Children.Add(SelectableText(explanation, 10, false, new SolidColorBrush(Color.FromRgb(96, 116, 143)), new Thickness(0, 0, 0, 6)));
        var codeBox = SelectableText(code, 10, false, new SolidColorBrush(Color.FromRgb(38, 52, 69)), new Thickness(0));
        codeBox.MaxHeight = 210;
        codeBox.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
        var codeBorder = new Border { Background = new SolidColorBrush(Color.FromRgb(247, 250, 255)), BorderBrush = new SolidColorBrush(Color.FromRgb(229, 237, 248)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(8), Padding = new Thickness(8), Child = codeBox };
        panel.Children.Add(codeBorder);
        var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 8, 0, 0) };
        var copy = new Button { Content = "复制代码", Padding = new Thickness(10, 5, 10, 5), Margin = new Thickness(0, 0, 7, 0) };
        copy.Click += (_, _) => { Clipboard.SetText(code); ConnectionText.Text = "脚本代码已复制"; };
        var run = new Button { Content = "审核并运行", Padding = new Thickness(10, 5, 10, 5), Background = new SolidColorBrush(Color.FromRgb(22, 133, 248)), Foreground = Brushes.White, FontWeight = FontWeights.SemiBold };
        run.Click += async (_, _) => await ConfirmAndRunSharedScript(id, name, code);
        actions.Children.Add(copy); actions.Children.Add(run); panel.Children.Add(actions);
        card.Child = panel;
        MessageStack.Children.Add(card);
        ConversationScroll.ScrollToEnd();
    }

    private async Task ConfirmAndRunSharedScript(string id, string name, string code)
    {
        if (_busy) { AddMessage("小鱼智能", "当前已有任务运行，请结束后再启动脚本。"); return; }
        if (string.IsNullOrWhiteSpace(_arcpyPython) || !File.Exists(_arcpyPython))
        {
            AddMessage("小鱼智能", "未检测到 ArcGIS Pro 的 Python 环境。请在桌面端设置中检测 ArcGIS Pro 环境后重试。");
            return;
        }
        var preview = SelectableText(code, 9, false, new SolidColorBrush(Color.FromRgb(38, 52, 69)), new Thickness(0));
        preview.MaxHeight = 260;
        preview.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
        var panel = new StackPanel();
        panel.Children.Add(SelectableText("运行环境：" + _arcpyPython, 10, true, new SolidColorBrush(Color.FromRgb(57, 76, 101)), new Thickness(0, 0, 0, 5)));
        panel.Children.Add(SelectableText("安全提示：脚本将在当前 Windows 用户权限下运行，并可能读取或修改本机文件及 ArcGIS 工程数据。请先检查完整源码。", 10, false, Brushes.Firebrick, new Thickness(0, 0, 0, 6)));
        panel.Children.Add(new Border { Background = new SolidColorBrush(Color.FromRgb(247, 250, 255)), BorderBrush = new SolidColorBrush(Color.FromRgb(229, 237, 248)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(8), Padding = new Thickness(8), Child = preview });
        var confirmation = CreateInlineConfirmation("确认运行脚本：" + name, "完整源码将在下方显示。只有点击确认后才会启动 ArcGIS Pro Python 环境。", "共享脚本库草稿 · " + id, panel);
        MessageStack.Children.Add(confirmation.Card);
        ConversationScroll.ScrollToEnd();
        if (!await confirmation.Decision)
        {
            await UpdateSharedScriptState(id, "canceled", append: true);
            AddMessage("小鱼智能", "已取消脚本运行，脚本仍保留在共享脚本库中。");
            return;
        }
        await ExecuteSharedScript(id, name, code);
    }

    private async Task ExecuteSharedScript(string id, string name, string code)
    {
        _busy = true;
        _activeSharedScriptId = id;
        _scriptCancellationRequested = false;
        SendButton.Visibility = Visibility.Collapsed;
        StopButton.Visibility = Visibility.Visible;
        var taskId = "";
        var scriptClock = System.Diagnostics.Stopwatch.StartNew();
        var tempPath = Path.Combine(Path.GetTempPath(), "XiaoYuGIS_" + Guid.NewGuid().ToString("N") + ".py");
        var output = new StringBuilder();
        var log = SelectableText("等待 ArcPy 输出…", 10, false, new SolidColorBrush(Color.FromRgb(57, 76, 101)), new Thickness(0));
        log.MaxHeight = 120;
        log.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
        var runCard = new Border { Background = new SolidColorBrush(Color.FromRgb(244, 248, 255)), BorderBrush = new SolidColorBrush(Color.FromRgb(222, 233, 249)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(10), Padding = new Thickness(10), Margin = new Thickness(34, 2, 4, 8), Child = new StackPanel() };
        var runPanel = (StackPanel)runCard.Child;
        runPanel.Children.Add(SelectableText("正在运行 · " + name, 11, true, new SolidColorBrush(Color.FromRgb(30, 128, 88)), new Thickness(0, 0, 0, 5)));
        runPanel.Children.Add(log);
        MessageStack.Children.Add(runCard);
        try
        {
            await File.WriteAllTextAsync(tempPath, code, new UTF8Encoding(false));
            taskId = await StartRemoteTask("ArcGIS Pro · Python 脚本 · " + name, "共享脚本：" + id);
            _activeSharedTaskId = taskId;
            await UpdateSharedScriptState(id, "running", "", taskId);
            var start = new ProcessStartInfo(_arcpyPython) { UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8 };
            start.ArgumentList.Add(tempPath);
            _scriptProcess = new Process { StartInfo = start, EnableRaisingEvents = true };
            _scriptProcess.OutputDataReceived += (_, args) => { if (args.Data != null) QueueScriptOutput(args.Data); };
            _scriptProcess.ErrorDataReceived += (_, args) => { if (args.Data != null) QueueScriptOutput("错误：" + args.Data); };
            _scriptOutputTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(500) };
            _scriptOutputTimer.Tick += async (_, _) => await FlushScriptOutput(id, taskId, output, log);
            _scriptOutputTimer.Start();
            if (!_scriptProcess.Start()) throw new InvalidOperationException("无法启动 ArcGIS Pro Python 进程。");
            _scriptProcess.BeginOutputReadLine();
            _scriptProcess.BeginErrorReadLine();
            ConnectionText.Text = "ArcPy 脚本运行中 · 日志实时同步";
            await _scriptProcess.WaitForExitAsync();
            await Task.Delay(150);
            _scriptOutputTimer.Stop();
            while (_scriptOutputFlushInProgress) await Task.Delay(50);
            await FlushScriptOutput(id, taskId, output, log, true);
            var canceled = _scriptCancellationRequested;
            var success = _scriptProcess.ExitCode == 0 && !canceled;
            var state = canceled ? "canceled" : success ? "succeeded" : "failed";
            await UpdateSharedScriptState(id, state, "", taskId, true);
            var finalText = canceled ? "脚本运行已取消。" : success ? "脚本运行成功。" : "脚本运行失败，退出代码：" + _scriptProcess.ExitCode;
            if (output.Length > 0) finalText += "\n\n" + output;
            runPanel.Children[0] = SelectableText((success ? "运行完成 · " : "运行失败 · ") + name, 11, true, success ? new SolidColorBrush(Color.FromRgb(30, 128, 88)) : Brushes.Firebrick, new Thickness(0, 0, 0, 5));
            await FinishRemoteTask(taskId, success, finalText, error: success || canceled ? "" : finalText, stateOverride: canceled ? "已取消" : "", elapsedSeconds: scriptClock.Elapsed.TotalSeconds);
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = finalText });
            await SaveSessionMessage("assistant", finalText);
            AddMessage("小鱼智能", finalText);
            ConnectionText.Text = success ? "ArcPy 脚本运行完成" : "ArcPy 脚本运行失败";
        }
        catch (Exception ex)
        {
            var error = "ArcPy 脚本运行错误：" + ex.Message;
            try { await UpdateSharedScriptState(id, "failed", error, taskId, true); } catch { }
            await FinishRemoteTask(taskId, false, error, error: ex.Message);
            AddMessage("小鱼智能", error);
            ConnectionText.Text = error;
        }
        finally
        {
            _scriptOutputTimer?.Stop(); _scriptOutputTimer = null;
            _scriptProcess?.Dispose(); _scriptProcess = null;
            try { if (File.Exists(tempPath)) File.Delete(tempPath); } catch { }
            _activeSharedScriptId = _activeSharedTaskId = "";
            _busy = false; SendButton.Visibility = Visibility.Visible; StopButton.Visibility = Visibility.Collapsed;
        }
    }

    private async Task FlushScriptOutput(string scriptId, string taskId, StringBuilder output, TextBox log, bool force = false)
    {
        if (_scriptOutputFlushInProgress) return;
        var batch = new List<string>();
        while (_scriptOutputQueue.TryDequeue(out var line))
        {
            Interlocked.Decrement(ref _scriptQueuedLineCount);
            batch.Add(line);
            if (batch.Sum(item => item.Length) >= 4096) break;
        }
        if (batch.Count == 0) return;
        _scriptOutputFlushInProgress = true;
        var text = string.Join(Environment.NewLine, batch) + Environment.NewLine;
        output.Append(text);
        if (output.Length > 200_000) output.Remove(0, output.Length - 200_000);
        log.Text = output.ToString();
        log.CaretIndex = log.Text.Length;
        log.ScrollToEnd();
        await UpdateRemoteTaskProgress(taskId, null, text.TrimEnd().Split('\n').LastOrDefault() ?? "ArcPy 正在运行");
        try { await UpdateSharedScriptState(scriptId, "running", text, taskId, true); }
        catch (Exception ex) { ConnectionText.Text = "脚本日志暂未同步：" + ex.Message; }
        finally { _scriptOutputFlushInProgress = false; }
    }

    private void QueueScriptOutput(string line)
    {
        if (line.Length > 16_384) line = line[..16_384] + " …（该行过长，已截断）";
        if (Interlocked.Increment(ref _scriptQueuedLineCount) > 1000)
        {
            Interlocked.Decrement(ref _scriptQueuedLineCount);
            return;
        }
        _scriptOutputQueue.Enqueue(line);
    }

    private void PromptBox_TextChanged(object sender, TextChangedEventArgs e)
    {
        if (PromptBox != null && PromptPlaceholder != null)
            PromptPlaceholder.Visibility = string.IsNullOrEmpty(PromptBox.Text) ? Visibility.Visible : Visibility.Collapsed;
    }

    private void AddResultCard(string title, string detail, string outputPath)
    {
        var card = new Border { Background = Brushes.White, BorderBrush = new SolidColorBrush(Color.FromRgb(208, 226, 248)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(11), Padding = new Thickness(11), Margin = new Thickness(28, 2, 4, 8) };
        var layout = new StackPanel();
        layout.Children.Add(SelectableText("✓  " + title, 13, true, new SolidColorBrush(Color.FromRgb(32, 166, 117)), new Thickness(0)));
        layout.Children.Add(SelectableText(detail, 11, false, new SolidColorBrush(Color.FromRgb(38, 52, 69)), new Thickness(2, 7, 2, 7)));
        var open = new Button { Content = "打开输出位置", HorizontalAlignment = HorizontalAlignment.Right, Padding = new Thickness(9, 5, 9, 5) };
        open.Click += (_, _) =>
        {
            try { Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{outputPath}\"") { UseShellExecute = true }); }
            catch (Exception ex) { MessageBox.Show("无法打开输出位置：" + ex.Message); }
        };
        layout.Children.Add(open);
        card.Child = layout;
        MessageStack.Children.Add(card);
        ConversationScroll.ScrollToEnd();
    }

    private StackPanel AddExecutionCard(string title, params string[] steps)
    {
        var card = new Border { Background = new SolidColorBrush(Color.FromRgb(244, 248, 255)), BorderBrush = new SolidColorBrush(Color.FromRgb(222, 233, 249)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(12), Padding = new Thickness(12), Margin = new Thickness(28, 3, 4, 8) };
        var layout = new StackPanel();
        var heading = SelectableText("🟢 正在执行任务 · " + title, 12, true, new SolidColorBrush(Color.FromRgb(30, 128, 88)), new Thickness(0, 0, 0, 7));
        layout.Children.Add(heading);
        var stepPanel = new StackPanel { Margin = new Thickness(3, 0, 0, 0) };
        foreach (var step in steps)
            stepPanel.Children.Add(SelectableText("◷  " + step, 11, false, new SolidColorBrush(Color.FromRgb(40, 68, 104)), new Thickness(0, 3, 0, 3)));
        layout.Children.Add(stepPanel);
        card.Child = layout;
        MessageStack.Children.Add(card);
        ConversationScroll.ScrollToEnd();
        return layout;
    }

    private InlineConfirmation CreateInlineConfirmation(string title, string description, string summary, UIElement? details = null, Func<string?>? validate = null)
    {
        var decision = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        var body = new StackPanel();
        var heading = new Border
        {
            Background = new SolidColorBrush(Color.FromRgb(235, 244, 255)),
            CornerRadius = new CornerRadius(9),
            Padding = new Thickness(9, 7, 9, 7),
            Margin = new Thickness(0, 0, 0, 8),
            Child = new TextBlock { Text = "◇  待确认操作", Foreground = new SolidColorBrush(Color.FromRgb(23, 105, 197)), FontWeight = FontWeights.SemiBold, FontSize = 11 }
        };
        body.Children.Add(heading);
        body.Children.Add(SelectableText(title, 12, true, new SolidColorBrush(Color.FromRgb(25, 52, 85)), new Thickness(0, 0, 0, 5)));
        body.Children.Add(SelectableText(description, 10, false, new SolidColorBrush(Color.FromRgb(96, 116, 143)), new Thickness(0, 0, 0, 5)));
        if (!string.IsNullOrWhiteSpace(summary))
        {
            var summaryBorder = new Border
            {
                Background = new SolidColorBrush(Color.FromRgb(247, 250, 255)),
                BorderBrush = new SolidColorBrush(Color.FromRgb(229, 237, 248)),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(8),
                Padding = new Thickness(9),
                Margin = new Thickness(0, 2, 0, 8),
                Child = SelectableText(summary, 10, false, new SolidColorBrush(Color.FromRgb(57, 76, 101)), new Thickness(0))
            };
            body.Children.Add(summaryBorder);
        }
        if (details != null) body.Children.Add(details);
        var state = new TextBlock
        {
            Text = "请核对操作内容，确认后插件会在当前工程中继续执行。",
            Foreground = new SolidColorBrush(Color.FromRgb(112, 131, 157)),
            TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 5, 0, 8),
            FontSize = 10
        };
        body.Children.Add(state);
        var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        var cancel = new Button
        {
            Content = "取消",
            MinWidth = 66,
            Padding = new Thickness(12, 6, 12, 6),
            Margin = new Thickness(0, 0, 7, 0),
            Background = Brushes.White,
            Foreground = new SolidColorBrush(Color.FromRgb(74, 93, 119)),
            BorderBrush = new SolidColorBrush(Color.FromRgb(213, 225, 241)),
            BorderThickness = new Thickness(1),
            Cursor = Cursors.Hand
        };
        var confirm = new Button
        {
            Content = "确认并继续",
            MinWidth = 96,
            Padding = new Thickness(12, 6, 12, 6),
            Background = new SolidColorBrush(Color.FromRgb(22, 133, 248)),
            Foreground = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(22, 133, 248)),
            BorderThickness = new Thickness(1),
            FontWeight = FontWeights.SemiBold,
            Cursor = Cursors.Hand
        };
        Action cancelDecision = () =>
        {
            cancel.IsEnabled = false;
            confirm.IsEnabled = false;
            state.Text = "已取消，插件不会执行这项操作。";
            decision.TrySetResult(false);
        };
        cancel.Click += (_, _) => cancelDecision();
        confirm.Click += (_, _) =>
        {
            var validationError = validate?.Invoke();
            if (!string.IsNullOrWhiteSpace(validationError))
            {
                state.Text = validationError;
                state.Foreground = Brushes.Firebrick;
                return;
            }
            cancel.IsEnabled = false;
            confirm.IsEnabled = false;
            state.Text = "已确认，正在当前工程中执行……";
            state.Foreground = new SolidColorBrush(Color.FromRgb(30, 128, 88));
            decision.TrySetResult(true);
        };
        actions.Children.Add(cancel);
        actions.Children.Add(confirm);
        body.Children.Add(actions);
        var card = new Border
        {
            Background = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(199, 221, 248)),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(12),
            Padding = new Thickness(12),
            Margin = new Thickness(34, 4, 4, 9),
            Child = body
        };
        return new InlineConfirmation(card, decision.Task, cancelDecision);
    }

    private void CompleteExecutionCard(StackPanel card, string title, string outputLabel, string outputValue, string metric = "")
    {
        card.Children.Clear();
        card.Children.Add(new TextBlock { Text = "✅  " + title + "  ✓", FontWeight = FontWeights.Bold, Foreground = new SolidColorBrush(Color.FromRgb(31, 151, 93)), FontSize = 12, Margin = new Thickness(0, 0, 0, 7) });
        AddResultLine(card, "▤", outputLabel, outputValue);
        if (!string.IsNullOrWhiteSpace(metric)) AddResultLine(card, "▥", "执行结果", metric);
        ConversationScroll.ScrollToEnd();
    }

    private static void AddResultLine(Panel panel, string icon, string label, string value)
    {
        var line = new Grid { Margin = new Thickness(0, 3, 0, 3) };
        line.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(23) });
        line.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(85) });
        line.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        var iconText = new TextBlock { Text = icon, Foreground = new SolidColorBrush(Color.FromRgb(28, 133, 239)), FontSize = 12, VerticalAlignment = VerticalAlignment.Top };
        var labelText = new TextBlock { Text = label, Foreground = new SolidColorBrush(Color.FromRgb(100, 119, 145)), FontSize = 10, VerticalAlignment = VerticalAlignment.Top };
        var valueText = new TextBlock { Text = value, Foreground = new SolidColorBrush(Color.FromRgb(38, 52, 69)), FontSize = 10, TextWrapping = TextWrapping.Wrap };
        Grid.SetColumn(iconText, 0); Grid.SetColumn(labelText, 1); Grid.SetColumn(valueText, 2);
        line.Children.Add(iconText); line.Children.Add(labelText); line.Children.Add(valueText); panel.Children.Add(line);
    }

    private async void Send_Click(object sender, RoutedEventArgs e) => await SendPrompt();

    private async Task SendPrompt()
    {
        if (_externalMode)
        {
            CopyExternalTask();
            return;
        }
        var prompt = PromptBox.Text.Trim();
        if (_busy || (prompt.Length == 0 && _attachments.Count == 0)) return;
        if (ModelBox.SelectedItem is ComboBoxItem model)
        {
            _providerId = model.Tag?.ToString() ?? "";
            _providerLabel = model.Content?.ToString() ?? "模型";
        }
        if (string.IsNullOrEmpty(_providerId) || _providerId == "__standalone__")
        {
            var standalone = StandaloneAiSettings.Load();
            if (string.IsNullOrWhiteSpace(standalone.ApiKey) || string.IsNullOrWhiteSpace(standalone.Model))
            {
                ShowPluginSettings();
                return;
            }
            _providerId = "__standalone__";
        }
        var outgoingAttachments = await BuildAttachmentPayload();
        var visiblePrompt = prompt.Length == 0 ? "请分析我附加的内容。" : prompt;
        var historyPrompt = outgoingAttachments.Count == 0 ? visiblePrompt : visiblePrompt + "\n\n附件：" + string.Join("、", outgoingAttachments.Select(item => item.GetValueOrDefault("name")));
        _attachments.Clear();
        RenderAttachments();
        var useStandalone = _providerId == "__standalone__";
        AddMessage("你", historyPrompt, true);
        var requestHistory = _chatHistory.ToArray();
        _chatHistory.Add(new Dictionary<string, string> { ["role"] = "user", ["content"] = historyPrompt });
        PromptBox.Clear();
        _busy = true;
        var thinking = AddThinkingIndicator();
        var taskId = "";
        var sharedScriptId = "";
        var sharedScriptName = "";
        var sharedScriptCode = "";
        var sharedScriptSaveError = "";
        _requestCts = new CancellationTokenSource();
        SendButton.Visibility = Visibility.Collapsed;
        StopButton.Visibility = Visibility.Visible;
        try
        {
            await SaveSessionMessage("user", historyPrompt);
            taskId = await StartRemoteTask("ArcGIS Pro · 智能对话", historyPrompt);
            string answer;
            if (useStandalone)
                answer = await RequestStandaloneAi(visiblePrompt, outgoingAttachments);
            else
            {
                try
                {
                    if (!await EnsureBridge()) throw new InvalidOperationException("桌面桥接未启动。");
                    var context = new { project = _projectName, map = _mapName, maps = _mapNames, point_layers = _pointLayers, spatial_reference = _spatialReference, scale = _scale, extent = _extent, layers = _layerDetails, layer_fields = _featureLayerFields, bookmarks = _bookmarks, layouts = _layoutNames, layout_text_elements = _layoutTextElements };
                    using var request = Authorized(HttpMethod.Post, "/api/v1/chat");
                    request.Content = new StringContent(JsonSerializer.Serialize(new { prompt = visiblePrompt, attachments = outgoingAttachments, provider_id = _providerId, agent_id = _agentId, context, history = requestHistory, knowledge = _useKnowledge, allow_pro_plan = true }), Encoding.UTF8, "application/json");
                    using var response = await Client.SendAsync(request, _requestCts.Token);
                    var text = await response.Content.ReadAsStringAsync();
                    using var data = JsonDocument.Parse(text);
                    if (!response.IsSuccessStatusCode)
                        throw new InvalidOperationException(data.RootElement.TryGetProperty("message", out var error) ? error.GetString() : $"模型请求失败（HTTP {(int)response.StatusCode}）");
                    if (data.RootElement.TryGetProperty("ui_action", out var uiAction) && uiAction.ValueKind == JsonValueKind.Object)
                    {
                        MessageStack.Children.Remove(thinking);
                        StopButton.Visibility = Visibility.Collapsed;
                        if (await TryExecuteUiAction(uiAction, taskId)) return;
                    }
                    if (data.RootElement.TryGetProperty("plan", out var plan) && plan.ValueKind == JsonValueKind.Object)
                    {
                        MessageStack.Children.Remove(thinking);
                        StopButton.Visibility = Visibility.Collapsed;
                        if (plan.TryGetProperty("workflow_steps", out var workflowSteps) && workflowSteps.ValueKind == JsonValueKind.Array)
                        {
                            if (await TryExecutePlannedWorkflow(plan, taskId)) return;
                        }
                        else if (await TryExecutePlannedOperation(plan, taskId)) return;
                    }
                    answer = data.RootElement.GetProperty("answer").GetString() ?? "模型没有返回文本。";
                    if (data.RootElement.TryGetProperty("script", out var scriptElement) && scriptElement.ValueKind == JsonValueKind.Object
                        && scriptElement.TryGetProperty("code", out var scriptCodeElement))
                    {
                        sharedScriptName = scriptElement.TryGetProperty("name", out var scriptNameElement) ? scriptNameElement.GetString() ?? "ArcGIS Pro 脚本" : "ArcGIS Pro 脚本";
                        sharedScriptCode = scriptCodeElement.GetString() ?? "";
                        if (!string.IsNullOrWhiteSpace(sharedScriptCode))
                        {
                            try
                            {
                                var saved = await SaveSharedScript(sharedScriptName, sharedScriptCode);
                                sharedScriptId = saved.GetProperty("id").GetString() ?? "";
                            }
                            catch (Exception saveError) { sharedScriptSaveError = saveError.Message; }
                        }
                    }
                }
                catch when (!string.IsNullOrWhiteSpace(StandaloneAiSettings.Load().ApiKey))
                {
                    answer = await RequestStandaloneAi(visiblePrompt, outgoingAttachments);
                    ConnectionText.Text = "桌面端暂不可用 · 已切换为本机模型";
                }
            }
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = answer });
            await SaveSessionMessage("assistant", answer);
            await FinishRemoteTask(taskId, true, answer);
            MessageStack.Children.Remove(thinking);
            var displayAnswer = answer;
            if (!string.IsNullOrWhiteSpace(sharedScriptId))
                displayAnswer = Regex.Replace(answer, @"```\s*(?:python|py|arcpy)\s*\r?\n.*?```", "", RegexOptions.IgnoreCase | RegexOptions.Singleline).Trim();
            if (!string.IsNullOrWhiteSpace(sharedScriptSaveError))
                displayAnswer += "\n\n草稿自动保存失败：" + sharedScriptSaveError + "。以上仍保留模型生成的完整代码，请复制后在桌面端脚本页保存。";
            if (!string.IsNullOrWhiteSpace(displayAnswer)) AddMessage("小鱼智能", displayAnswer);
            if (!string.IsNullOrWhiteSpace(sharedScriptId)) AddSharedScriptCard(sharedScriptId, sharedScriptName, sharedScriptCode, displayAnswer);
            ConnectionText.Text = "回复完成 · " + _providerLabel;
        }
        catch (OperationCanceledException) { await FinishRemoteTask(taskId, false, "用户停止了当前请求。", error: "已取消"); MessageStack.Children.Remove(thinking); AddMessage("小鱼智能", "已停止当前模型请求。"); }
        catch (Exception ex) { await FinishRemoteTask(taskId, false, ex.Message, error: ex.Message); MessageStack.Children.Remove(thinking); AddMessage("小鱼智能", "请求失败：" + ex.Message); }
        finally { MessageStack.Children.Remove(thinking); _busy = false; _requestCts?.Dispose(); _requestCts = null; SendButton.Visibility = Visibility.Visible; StopButton.Visibility = Visibility.Collapsed; }
    }

    private FrameworkElement AddThinkingIndicator()
    {
        var row = new Grid { Margin = new Thickness(2, 5, 2, 5), HorizontalAlignment = HorizontalAlignment.Stretch };
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        var avatar = new Border
        {
            Width = 27, Height = 27, CornerRadius = new CornerRadius(14),
            Background = new SolidColorBrush(Color.FromRgb(226, 241, 255)), Margin = new Thickness(0, 0, 7, 0),
            Child = new Image { Source = new System.Windows.Media.Imaging.BitmapImage(new Uri("pack://application:,,,/XiaoYuGIS.AddIn;component/Images/XiaoYu.png")), Stretch = Stretch.Uniform, Margin = new Thickness(3) }
        };
        var dots = new TextBlock { Text = "●  ●  ●", FontSize = 10, Foreground = new SolidColorBrush(Color.FromRgb(22, 133, 248)), VerticalAlignment = VerticalAlignment.Center };
        var label = new TextBlock { Text = "小鱼正在思考", FontSize = 10, Foreground = new SolidColorBrush(Color.FromRgb(89, 116, 151)), Margin = new Thickness(0, 0, 9, 0), VerticalAlignment = VerticalAlignment.Center };
        var content = new StackPanel { Orientation = Orientation.Horizontal };
        content.Children.Add(label);
        content.Children.Add(dots);
        var bubble = new Border { Child = content, Background = Brushes.White, BorderBrush = new SolidColorBrush(Color.FromRgb(224, 234, 247)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(11), Padding = new Thickness(11, 9, 11, 9), HorizontalAlignment = HorizontalAlignment.Left };
        Grid.SetColumn(avatar, 0); Grid.SetColumn(bubble, 1);
        row.Children.Add(avatar); row.Children.Add(bubble);
        MessageStack.Children.Add(row);
        var animation = new System.Windows.Media.Animation.DoubleAnimation(0.35, 1, TimeSpan.FromMilliseconds(520)) { AutoReverse = true, RepeatBehavior = System.Windows.Media.Animation.RepeatBehavior.Forever };
        dots.BeginAnimation(OpacityProperty, animation);
        ConversationScroll.ScrollToEnd();
        return row;
    }

    private async Task<bool> TryRunClip()
    {
        if (_featureLayers.Length < 2) { AddMessage("小鱼智能", "裁剪至少需要两个矢量要素图层，请先将输入图层和裁剪边界添加到当前地图。"); return true; }
        var inputBox = new ComboBox { ItemsSource = _featureLayers, SelectedIndex = Math.Max(0, Array.FindIndex(_featureLayers, name => name.Contains("道路", StringComparison.OrdinalIgnoreCase))), Margin = new Thickness(0, 3, 0, 10), MinWidth = 270 };
        var clipIndex = Array.FindIndex(_featureLayers, name => name.Contains("行政区", StringComparison.OrdinalIgnoreCase) || name.Contains("边界", StringComparison.OrdinalIgnoreCase));
        var clipBox = new ComboBox { ItemsSource = _featureLayers, SelectedIndex = clipIndex >= 0 ? clipIndex : Math.Min(1, _featureLayers.Length - 1), Margin = new Thickness(0, 3, 0, 12), MinWidth = 270 };
        var dialogPanel = new StackPanel { Margin = new Thickness(18) };
        dialogPanel.Children.Add(new TextBlock { Text = "输入图层", FontWeight = FontWeights.SemiBold }); dialogPanel.Children.Add(inputBox);
        dialogPanel.Children.Add(new TextBlock { Text = "裁剪边界", FontWeight = FontWeights.SemiBold }); dialogPanel.Children.Add(clipBox);
        var confirmButton = new Button { Content = "确认参数并选择输出位置", IsDefault = true, Padding = new Thickness(10, 7, 10, 7), HorizontalAlignment = HorizontalAlignment.Right };
        dialogPanel.Children.Add(confirmButton);
        var dialog = new Window { Title = "Clip · 参数确认", Content = dialogPanel, SizeToContent = SizeToContent.WidthAndHeight, WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = Application.Current.MainWindow, ResizeMode = ResizeMode.NoResize };
        confirmButton.Click += (_, _) => dialog.DialogResult = true;
        if (dialog.ShowDialog() != true) return true;
        var input = inputBox.SelectedItem?.ToString() ?? _featureLayers[0];
        var clip = clipBox.SelectedItem?.ToString() ?? _featureLayers[1];
        if (input == clip) { MessageBox.Show("输入图层和裁剪边界不能是同一个图层。", "参数错误"); return true; }
        var save = new SaveFileDialog { Title = "选择裁剪结果", Filter = "Shapefile (*.shp)|*.shp", FileName = "XiaoYu_Clip.shp", OverwritePrompt = true };
        if (save.ShowDialog() != true) return true;
        var taskId = await StartRemoteTask("ArcGIS Pro · Clip 裁剪", $"{input} → {clip}");
        var executionCard = AddExecutionCard("Clip 裁剪", "读取输入图层和行政区边界", "执行 Clip 裁剪", "将结果添加到当前地图");
        ConnectionText.Text = "正在运行 Clip 地理处理工具…";
        try
        {
            var result = await Geoprocessing.ExecuteToolAsync("analysis.Clip", Geoprocessing.MakeValueArray(input, clip, save.FileName));
            if (result.IsFailed)
            {
                var error = "裁剪失败：\n" + string.Join("\n", result.Messages.Select(message => message.Text));
                executionCard.Children.Clear(); executionCard.Children.Add(new TextBlock { Text = "❌  Clip 执行失败", FontWeight = FontWeights.Bold, Foreground = Brushes.Firebrick });
                executionCard.Children.Add(new TextBlock { Text = error, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0) });
                AddMessage("小鱼智能", error);
                await SaveSessionMessage("assistant", error);
                await FinishRemoteTask(taskId, false, error, save.FileName, error);
                return true;
            }
            var success = $"裁剪已完成，结果加入当前地图。\n输入：{input}\n裁剪边界：{clip}\n输出：{save.FileName}\n工具：ArcGIS Pro Clip";
            CompleteExecutionCard(executionCard, "任务执行完成", "结果图层", Path.GetFileNameWithoutExtension(save.FileName), "裁剪结果已添加到当前地图");
            await SaveSessionMessage("assistant", success);
            await FinishRemoteTask(taskId, true, success, save.FileName);
            ConnectionText.Text = "地理处理完成 · 结果已加入地图";
        }
        catch (Exception ex) { var error = "Clip 执行失败：" + ex.Message; executionCard.Children.Clear(); executionCard.Children.Add(new TextBlock { Text = "❌  " + error, TextWrapping = TextWrapping.Wrap, Foreground = Brushes.Firebrick }); AddMessage("小鱼智能", error); await SaveSessionMessage("assistant", error); await FinishRemoteTask(taskId, false, error, save.FileName, error); }
        return true;
    }

    private async Task<bool> TryRunBuffer()
    {
        if (_featureLayers.Length == 0) { AddMessage("小鱼智能", "当前地图没有可用于缓冲区分析的矢量要素图层。"); return true; }
        var input = new ComboBox { ItemsSource = _featureLayers, SelectedIndex = 0, Margin = new Thickness(0, 3, 0, 8), MinWidth = 260 };
        var distance = new TextBox { Text = "100 Meters", Margin = new Thickness(0, 3, 0, 10), MinWidth = 260 };
        var panel = new StackPanel { Margin = new Thickness(18) };
        panel.Children.Add(new TextBlock { Text = "输入图层", FontWeight = FontWeights.SemiBold }); panel.Children.Add(input);
        panel.Children.Add(new TextBlock { Text = "缓冲距离", FontWeight = FontWeights.SemiBold }); panel.Children.Add(distance);
        var button = new Button { Content = "确认参数并选择输出位置", IsDefault = true, Padding = new Thickness(10, 7, 10, 7), HorizontalAlignment = HorizontalAlignment.Right };
        panel.Children.Add(button);
        var window = new Window { Title = "Buffer · 参数确认", Content = panel, SizeToContent = SizeToContent.WidthAndHeight, WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = Application.Current.MainWindow, ResizeMode = ResizeMode.NoResize };
        button.Click += (_, _) => window.DialogResult = true;
        if (window.ShowDialog() != true) return true;
        if (string.IsNullOrWhiteSpace(distance.Text)) { MessageBox.Show("请填写有效的缓冲距离。"); return true; }
        var save = new SaveFileDialog { Title = "选择缓冲结果位置", Filter = "Shapefile (*.shp)|*.shp", FileName = "XiaoYu_Buffer.shp", OverwritePrompt = true };
        if (save.ShowDialog() != true) return true;
        await RunGeoprocessing("analysis.Buffer", Geoprocessing.MakeValueArray(input.SelectedItem?.ToString(), save.FileName, distance.Text.Trim()), save.FileName, "缓冲区", input.SelectedItem?.ToString() ?? "");
        return true;
    }

    private async Task<bool> TryRunProject()
    {
        if (_featureLayers.Length == 0) { AddMessage("小鱼智能", "当前地图没有可用于投影转换的矢量要素图层。"); return true; }
        var input = new ComboBox { ItemsSource = _featureLayers, SelectedIndex = 0, Margin = new Thickness(0, 3, 0, 8), MinWidth = 260 };
        var wkid = new TextBox { Text = "4490", Margin = new Thickness(0, 3, 0, 10), MinWidth = 260 };
        var panel = new StackPanel { Margin = new Thickness(18) };
        panel.Children.Add(new TextBlock { Text = "输入图层", FontWeight = FontWeights.SemiBold }); panel.Children.Add(input);
        panel.Children.Add(new TextBlock { Text = "目标坐标系 WKID", FontWeight = FontWeights.SemiBold }); panel.Children.Add(wkid);
        var button = new Button { Content = "确认参数并选择输出位置", IsDefault = true, Padding = new Thickness(10, 7, 10, 7), HorizontalAlignment = HorizontalAlignment.Right };
        panel.Children.Add(button);
        var window = new Window { Title = "Project · 参数确认", Content = panel, SizeToContent = SizeToContent.WidthAndHeight, WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = Application.Current.MainWindow, ResizeMode = ResizeMode.NoResize };
        button.Click += (_, _) => window.DialogResult = true;
        if (window.ShowDialog() != true) return true;
        if (!int.TryParse(wkid.Text, out var code) || code <= 0) { MessageBox.Show("WKID 必须是正整数。"); return true; }
        var save = new SaveFileDialog { Title = "选择投影结果位置", Filter = "Shapefile (*.shp)|*.shp", FileName = "XiaoYu_Project.shp", OverwritePrompt = true };
        if (save.ShowDialog() != true) return true;
        var spatialReference = $"{{\"wkid\":{code}}}";
        await RunGeoprocessing("management.Project", Geoprocessing.MakeValueArray(input.SelectedItem?.ToString(), save.FileName, spatialReference), save.FileName, "投影转换", input.SelectedItem?.ToString() ?? "");
        return true;
    }

    private async Task<bool> RunGeoprocessing(string tool, IEnumerable<string> arguments, string outputPath, string label, string inputName)
    {
        return await RunGeoprocessing(tool, arguments, outputPath, label, inputName, null);
    }

    private async Task<bool> RunGeoprocessing(string tool, IEnumerable<string> arguments, string outputPath, string label, string inputName, string? existingTaskId, string? mcpOperationId = null, bool finalizeTask = true)
    {
        var taskId = existingTaskId ?? await StartRemoteTask($"ArcGIS Pro · {label}", inputName);
        var executionCard = AddExecutionCard(label, "读取输入图层与参数", $"执行 {label} 地理处理工具", "将结果添加到当前地图");
        var progressBar = new ProgressBar { Minimum = 0, Maximum = 100, Height = 7, Margin = new Thickness(3, 5, 3, 2), Foreground = new SolidColorBrush(Color.FromRgb(29, 133, 239)), Background = new SolidColorBrush(Color.FromRgb(220, 232, 247)) };
        var progressLabel = SelectableText("正在准备地理处理工具…", 10, false, new SolidColorBrush(Color.FromRgb(78, 101, 130)), new Thickness(3, 2, 3, 0));
        executionCard.Children.Add(progressBar);
        executionCard.Children.Add(progressLabel);
        var started = System.Diagnostics.Stopwatch.StartNew();
        var lastProgressPost = 0L;
        await UpdateRemoteTaskProgress(taskId, 0, "正在准备地理处理工具", outputPath);
        ConnectionText.Text = $"正在运行 {label} 地理处理工具…";
        SendButton.Visibility = Visibility.Collapsed;
        StopButton.Visibility = Visibility.Visible;
        try
        {
            var safeEnvironments = new[] { new KeyValuePair<string, string>("overwriteOutput", "False") };
            var result = await Geoprocessing.ExecuteToolAsync(tool, arguments, safeEnvironments, _requestCts?.Token ?? CancellationToken.None, (eventName, value) =>
            {
                int? percent = eventName == "OnProgressPos" && value is int position ? Math.Clamp(position, 0, 100) : null;
                var message = eventName == "OnProgressMessage" ? value?.ToString() ?? "" : eventName == "OnBeginExecute" ? $"正在执行 {tool}" : eventName == "OnEndExecute" ? "地理处理工具已返回" : "";
                if (percent == null && string.IsNullOrWhiteSpace(message)) return;
                var now = Environment.TickCount64;
                var previous = Interlocked.Read(ref lastProgressPost);
                if (now - previous < 650 && percent != 100) return;
                Interlocked.Exchange(ref lastProgressPost, now);
                System.Windows.Application.Current.Dispatcher.BeginInvoke(new Action(() =>
                {
                    if (percent.HasValue) progressBar.Value = percent.Value;
                    if (!string.IsNullOrWhiteSpace(message)) progressLabel.Text = (percent.HasValue ? $"{percent.Value}% · " : "") + message;
                }));
                _ = UpdateRemoteTaskProgress(taskId, percent, message, outputPath);
            }, GPExecuteToolFlags.Default);
            if (result.IsFailed)
            {
                var error = $"{label}失败：\n" + string.Join("\n", result.Messages.Select(message => message.Text));
                executionCard.Children.Clear(); executionCard.Children.Add(new TextBlock { Text = $"❌  {label}执行失败", FontWeight = FontWeights.Bold, Foreground = Brushes.Firebrick });
                executionCard.Children.Add(new TextBlock { Text = error, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0) });
                AddMessage("小鱼智能", error); _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = error }); await SaveSessionMessage("assistant", error); if (finalizeTask) await FinishRemoteTask(taskId, false, error, outputPath, error, mcpOperationId ?? "", resultLayers: Array.Empty<string>(), elapsedSeconds: started.Elapsed.TotalSeconds); return false;
            }
            var outputLayer = await FindActiveLayer(Path.GetFileNameWithoutExtension(outputPath));
            var resultLayers = outputLayer == null ? Array.Empty<string>() : new[] { outputLayer.Name };
            var gpMessages = string.Join("\n", result.Messages.Select(message => message.Text).Where(message => !string.IsNullOrWhiteSpace(message)).TakeLast(8));
            var success = $"{label}完成，耗时 {started.Elapsed.TotalSeconds:F1} 秒。\n输入：{inputName}\n输出：{outputPath}\n工具：{tool}\n结果图层：{(resultLayers.Length > 0 ? string.Join("、", resultLayers) : "未在当前地图中检测到同名图层")}" + (string.IsNullOrWhiteSpace(gpMessages) ? "" : "\nArcGIS Pro 处理信息：\n" + gpMessages);
            CompleteExecutionCard(executionCard, "任务执行完成", "结果图层", resultLayers.Length > 0 ? string.Join("、", resultLayers) : Path.GetFileNameWithoutExtension(outputPath), $"输出位置：{outputPath} · 耗时：{started.Elapsed.TotalSeconds:F1} 秒");
            if (resultLayers.Length > 0)
            {
                var zoom = new Button { Content = "◎  缩放到结果", Margin = new Thickness(0, 6, 0, 0), Padding = new Thickness(9, 5, 9, 5), HorizontalAlignment = HorizontalAlignment.Left };
                zoom.Click += async (_, _) => await ZoomToLayerByName(resultLayers[0]); executionCard.Children.Add(zoom);
            }
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = success }); await SaveSessionMessage("assistant", success);
            if (finalizeTask) await FinishRemoteTask(taskId, true, success, outputPath, mcpOperationId: mcpOperationId ?? "", resultLayers: resultLayers, elapsedSeconds: started.Elapsed.TotalSeconds);
            await SyncContext(refreshDetails: true);
            ConnectionText.Text = $"{label}完成 · 结果已加入地图";
            return true;
        }
        catch (OperationCanceledException)
        {
            var expired = _activeMcpCancelState == "expired";
            var canceled = expired
                ? "操作确认已过期，ArcGIS Pro 已停止当前地理处理操作。"
                : "任务已停止，ArcGIS Pro 已取消当前地理处理操作。";
            executionCard.Children.Clear();
            executionCard.Children.Add(new TextBlock { Text = "⏹  " + canceled, TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Color.FromRgb(112, 131, 157)) });
            AddMessage("小鱼智能", canceled);
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = canceled });
            await SaveSessionMessage("assistant", canceled);
            if (finalizeTask) await FinishRemoteTask(taskId, false, canceled, outputPath, expired ? "操作确认已过期" : "用户取消操作", mcpOperationId ?? "", expired ? "已过期" : "已取消", elapsedSeconds: started.Elapsed.TotalSeconds);
            ConnectionText.Text = expired ? "地理处理操作已过期" : "地理处理已停止";
            return false;
        }
        catch (Exception ex)
        {
            var error = $"{label}执行失败：{ex.Message}";
            executionCard.Children.Clear(); executionCard.Children.Add(new TextBlock { Text = "❌  " + error, TextWrapping = TextWrapping.Wrap, Foreground = Brushes.Firebrick });
            AddMessage("小鱼智能", error); _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = error }); await SaveSessionMessage("assistant", error); if (finalizeTask) await FinishRemoteTask(taskId, false, error, outputPath, error, mcpOperationId ?? "", elapsedSeconds: started.Elapsed.TotalSeconds); return false;
        }
    }

    private async Task<bool> TryExecuteUiAction(JsonElement action, string taskId, string mcpOperationId = "")
    {
        Task FinishActionTask(bool success, string result, string output = "", string error = "", string stateOverride = "")
            => FinishRemoteTask(taskId, success, result, output, error, mcpOperationId, stateOverride);
        var actionId = action.TryGetProperty("action_id", out var idValue) ? idValue.GetString() ?? "" : "";
        var arguments = action.TryGetProperty("arguments", out var argsValue) && argsValue.ValueKind == JsonValueKind.Object ? argsValue : default;
        string Arg(string name) => arguments.ValueKind == JsonValueKind.Object && arguments.TryGetProperty(name, out var value) ? value.ToString() : "";
        var summary = action.TryGetProperty("summary", out var summaryValue) ? summaryValue.GetString() ?? actionId : actionId;
        var layerName = Arg("layer_name");
        var newLayerName = Arg("new_name");
        var positionText = Arg("position");
        var transparencyText = Arg("transparency");
        var symbolSizeText = Arg("symbol_size");
        var selectionModeText = Arg("selection_mode");
        var mapName = Arg("map_name");
        var xminText = Arg("xmin"); var yminText = Arg("ymin"); var xmaxText = Arg("xmax"); var ymaxText = Arg("ymax"); var wkidText = Arg("wkid");
        var xText = Arg("x"); var yText = Arg("y"); var fontSizeText = Arg("font_size");
        var colorText = Arg("color");
        var filePath = Arg("file_path");
        var whereClause = Arg("where_clause");
        var valueText = Arg("value");
        var fieldName = Arg("field");
        var categoryValue = Arg("category_value");
        var classValue = Arg("class_value");
        var classificationMethodText = Arg("classification_method");
        var classCountText = Arg("class_count");
        var layoutName = Arg("layout_name");
        var elementName = Arg("element_name");
        var text = Arg("text");
        var visible = arguments.ValueKind == JsonValueKind.Object && arguments.TryGetProperty("visible", out var visibleValue) && visibleValue.ValueKind == JsonValueKind.True;
        System.Windows.Media.Color? ParseSymbolColor()
        {
            try { return System.Windows.Media.ColorConverter.ConvertFromString(colorText) is System.Windows.Media.Color parsed ? parsed : null; }
            catch (FormatException) { return null; }
        }

        var supported = new HashSet<string>(StringComparer.Ordinal)
        {
            "map.zoom_full", "map.zoom_in", "map.zoom_out", "map.zoom_to_layer", "map.zoom_to_extent", "map.zoom_to_bookmark", "map.bookmark_create", "map.bookmark_remove", "map.rename", "map.zoom_selected", "layer.set_visibility", "layer.select", "layer.select_by_attribute", "layer.open_attribute_table", "layer.rename", "layer.remove", "layer.move", "layer.set_transparency", "layer.set_color", "layer.set_point_size", "layer.set_polygon_symbol", "layer.set_outline_color", "layer.set_line_width", "layer.renderer_unique_values", "layer.renderer_graduated_colors", "layer.set_category_color", "layer.set_class_color", "layer.set_labels", "layer.create_group", "layer.add_data",
            "selection.clear", "layout.list", "layout.create", "layout.add_legend", "layout.add_scale_bar", "layout.add_north_arrow", "layout.add_text", "layout.open", "layout.export_pdf", "layout.set_text", "layout.set_element_visibility", "project.list_maps", "project.open_map", "project.save", "project.save_as"
        };
        if (!supported.Contains(actionId)) return false;

        var description = actionId switch
        {
            "map.zoom_full" => "地图导航 · 缩放至完整范围",
            "map.zoom_in" => "地图导航 · 放大一级",
            "map.zoom_out" => "地图导航 · 缩小一级",
            "map.zoom_to_layer" => $"地图导航 · 缩放到图层「{layerName}」",
            "map.zoom_to_extent" => $"地图导航 · 缩放到坐标范围（WKID {wkidText}）",
            "map.zoom_to_bookmark" => $"地图导航 · 定位到书签「{Arg("bookmark_name")}」",
            "map.bookmark_create" => $"书签管理 · 保存当前范围为「{newLayerName}」",
            "map.bookmark_remove" => $"书签管理 · 删除书签「{Arg("bookmark_name")}」",
            "map.rename" => $"地图管理 · 将当前地图重命名为「{newLayerName}」",
            "map.zoom_selected" => "地图导航 · 缩放到已选要素",
            "layer.set_visibility" => $"图层目录 · 将「{layerName}」设为{(visible ? "可见" : "隐藏")}",
            "layer.select" => $"图层目录 · 选中「{layerName}」",
            "layer.select_by_attribute" => $"属性选择 · 从「{layerName}」中选择符合条件的要素",
            "layer.rename" => $"图层目录 · 将「{layerName}」重命名为「{newLayerName}」",
            "layer.remove" => $"图层目录 · 从当前地图移除「{layerName}」",
            "layer.move" => $"图层目录 · 调整「{layerName}」的绘制顺序",
            "layer.set_transparency" => $"图层目录 · 设置「{layerName}」透明度为 {transparencyText}%",
            "layer.set_color" => $"符号系统 · 将「{layerName}」颜色改为 {colorText}",
            "layer.set_point_size" => $"符号系统 · 将点图层「{layerName}」标记大小设为 {symbolSizeText} 磅",
            "layer.set_polygon_symbol" => $"符号系统 · 编辑面图层「{layerName}」的填充和轮廓",
            "layer.set_outline_color" => $"符号系统 · 将「{layerName}」面边线颜色改为 {colorText}",
            "layer.set_line_width" => $"符号系统 · 将「{layerName}」线宽设为 {valueText} 磅",
            "layer.renderer_unique_values" => $"符号系统 · 按字段「{fieldName}」为「{layerName}」创建唯一值分类",
            "layer.renderer_graduated_colors" => $"符号系统 · 按字段「{fieldName}」为「{layerName}」创建分级颜色",
            "layer.set_category_color" => $"符号系统 · 将「{layerName}」类别「{categoryValue}」设为 {colorText}",
            "layer.set_class_color" => $"符号系统 · 将「{layerName}」分级「{classValue}」设为 {colorText}",
            "layer.open_attribute_table" => $"界面操作 · 打开「{layerName}」属性表",
            "layer.set_labels" => $"图层标注 · 将「{layerName}」标注设为{(visible ? "开启" : "关闭")}",
            "layer.create_group" => $"图层目录 · 新建分组「{newLayerName}」",
            "layer.add_data" => "图层目录 · 添加本地 GIS 数据",
            "selection.clear" => "选择操作 · 清除当前地图中的要素选择",
            "layout.list" => "布局 · 列出当前工程中的布局",
            "layout.create" => $"制图交付 · 创建横向版面「{newLayerName}」并放入当前地图",
            "layout.add_legend" => $"制图交付 · 向「{layoutName}」添加图例",
            "layout.add_scale_bar" => $"制图交付 · 向「{layoutName}」添加比例尺",
            "layout.add_north_arrow" => $"制图交付 · 向「{layoutName}」添加指北针",
            "layout.add_text" => $"布局编辑 · 向「{layoutName}」添加文字元素「{elementName}」",
            "layout.open" => $"布局 · 打开「{layoutName}」",
            "layout.export_pdf" => $"布局 · 将「{layoutName}」导出为 PDF",
            "layout.set_text" => $"布局编辑 · 修改「{layoutName}」中的文字元素「{elementName}」",
            "layout.set_element_visibility" => $"布局编辑 · 将「{layoutName}」中的元素「{elementName}」设为{(visible ? "可见" : "隐藏")}",
            "project.save" => "工程管理 · 保存当前 ArcGIS Pro 工程",
            "project.list_maps" => "工程管理 · 查看工程中的地图",
            "project.open_map" => $"工程管理 · 打开地图「{mapName}」",
            "project.save_as" => "工程管理 · 将当前工程另存为新的 APRX 文件",
            _ => actionId
        };
        var details = new StackPanel();
        if (actionId is "layer.rename" or "layer.remove" or "layer.move" or "layer.set_transparency" or "layer.set_color" or "layer.set_point_size" or "layer.set_polygon_symbol" or "layer.set_outline_color" or "layer.set_line_width" or "layer.renderer_unique_values" or "layer.renderer_graduated_colors" or "layer.set_category_color" or "layer.set_class_color" or "layer.set_labels" or "layer.create_group" or "layer.add_data" or "map.bookmark_create" or "map.bookmark_remove" or "map.rename" or "map.zoom_to_extent" or "layer.select_by_attribute" or "layout.create" or "layout.add_text" or "project.open_map")
        {
            var operationDetail = actionId switch
            {
                "layer.rename" => $"目标图层：{layerName}\n新名称：{newLayerName}",
                "layer.remove" => $"目标图层：{layerName}\n此操作会从当前地图目录移除图层，不会删除磁盘上的源数据。",
                "layer.move" => $"目标图层：{layerName}\n目录位置：{(int.TryParse(positionText, out var position) ? (position < 0 ? "移至底部" : $"第 {position + 1} 层") : "未指定")}",
                "layer.set_color" => $"目标图层：{layerName}\n符号颜色：{colorText}\n适用于简单符号系统；复杂分类符号会提示不支持并保留原样。",
                "layer.set_point_size" => $"目标点图层：{layerName}\n标记大小：{symbolSizeText} 磅\n将更新简单、唯一值或分级符号中的点标记大小。",
                "layer.set_polygon_symbol" => $"目标面图层：{layerName}\n填充颜色：{Arg("fill_color")}\n填充显示：{(Arg("fill_visible") == "false" ? "关闭（透明填充）" : "保持或开启")}\n轮廓颜色：{Arg("outline_color")}\n轮廓宽度：{Arg("outline_width")} 磅\n将尽量保留当前简单或分类渲染结构，逐个更新其中的面符号。",
                "layer.set_outline_color" => $"目标图层：{layerName}\n边线颜色：{colorText}\n仅支持简单面符号，分类样式不会被覆盖。",
                "layer.set_line_width" => $"目标图层：{layerName}\n线宽：{valueText} 磅\n仅支持简单线符号。",
                "layer.renderer_unique_values" => $"目标图层：{layerName}\n分类字段：{fieldName}\nPro 将为字段中的不同值生成分类符号。",
                "layer.renderer_graduated_colors" => $"目标图层：{layerName}\n数值字段：{fieldName}\n分级方法：{classificationMethodText}\n级数：{classCountText}\n此操作会替换当前渲染器。",
                "layer.set_category_color" => $"目标图层：{layerName}\n字段：{fieldName}\n类别值：{categoryValue}\n颜色：{colorText}",
                "layer.set_class_color" => $"目标图层：{layerName}\n字段：{fieldName}\n分类标签或上限：{classValue}\n颜色：{colorText}",
                "layer.set_labels" => $"目标图层：{layerName}\n标注：{(visible ? "开启" : "关闭")}",
                "layer.select_by_attribute" => $"目标图层：{layerName}\n属性条件：{whereClause}\n只执行要素选择，不修改源数据。",
                "map.zoom_to_extent" => $"坐标范围：X {xminText} 至 {xmaxText}；Y {yminText} 至 {ymaxText}\n坐标系 WKID：{wkidText}\n只改变当前地图视图范围。",
                "layout.add_text" => $"布局：{layoutName}\n元素名称：{elementName}\n文字：{text}\n页面坐标：X {xText}、Y {yText}\n字号：{fontSizeText} 磅",
                "project.open_map" => $"将在当前工程中打开地图：{mapName}",
                "layer.create_group" => $"将在当前地图目录顶部创建分组：{newLayerName}",
                "layer.add_data" => string.IsNullOrWhiteSpace(filePath) ? "确认后选择本地矢量、栅格或图层包文件，并添加到当前地图。" : $"确认后添加文件：{filePath}",
                "map.bookmark_create" => $"将当前地图视图范围保存为新书签：{newLayerName}",
                "map.bookmark_remove" => $"将从当前地图删除书签：{Arg("bookmark_name")}",
                "map.rename" => $"当前地图：{_mapName}\n新名称：{newLayerName}",
                "layout.create" => $"版面名称：{newLayerName}\n版面标题：{(string.IsNullOrWhiteSpace(text) ? newLayerName : text)}\n页面：横向 A4\n内容：当前地图框与标题文字\n执行后会在 ArcGIS Pro 中打开新布局。",
                "layer.set_transparency" => $"目标图层：{layerName}\n透明度：{transparencyText}%（0% 不透明，100% 全透明）",
                _ => $"目标图层：{layerName}\n符号颜色：{colorText}"
            };
            details.Children.Add(new Border
            {
                Background = new SolidColorBrush(Color.FromRgb(241, 246, 255)),
                BorderBrush = new SolidColorBrush(Color.FromRgb(224, 235, 250)),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(8),
                Padding = new Thickness(9),
                Margin = new Thickness(0, 0, 0, 5),
                Child = SelectableText(operationDetail, 10, false, new SolidColorBrush(Color.FromRgb(48, 67, 94)), new Thickness(0))
            });
        }
        if (actionId == "layout.set_text")
            details.Children.Add(new Border
            {
                Background = new SolidColorBrush(Color.FromRgb(241, 246, 255)),
                BorderBrush = new SolidColorBrush(Color.FromRgb(224, 235, 250)),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(8),
                Padding = new Thickness(9),
                Child = SelectableText($"替换为：\n{text}", 10, false, new SolidColorBrush(Color.FromRgb(48, 67, 94)), new Thickness(0))
            });
        string? ValidateAction()
        {
            if (actionId is "map.zoom_to_layer" or "layer.set_visibility" or "layer.select" or "layer.select_by_attribute" or "layer.open_attribute_table" or "layer.rename" or "layer.remove" or "layer.move" or "layer.set_transparency" or "layer.set_color" or "layer.set_point_size" or "layer.set_polygon_symbol" or "layer.set_outline_color" or "layer.set_line_width" or "layer.renderer_unique_values" or "layer.renderer_graduated_colors" or "layer.set_category_color" or "layer.set_class_color" or "layer.set_labels")
                return _layers.Contains(layerName, StringComparer.OrdinalIgnoreCase) ? null : "目标图层不在当前地图中，请刷新工程上下文后重试。";
            if (actionId == "layer.set_polygon_symbol" && !_featureLayers.Contains(layerName, StringComparer.OrdinalIgnoreCase)) return "面符号编辑仅适用于矢量要素图层。";
            if (actionId == "layer.set_point_size" && !_pointLayers.Contains(layerName, StringComparer.OrdinalIgnoreCase)) return "点符号大小只支持当前地图中的矢量点图层。";
            if (actionId is "layer.renderer_unique_values" or "layer.renderer_graduated_colors" or "layer.set_category_color" or "layer.set_class_color")
            {
                if (!_featureLayers.Contains(layerName, StringComparer.OrdinalIgnoreCase)) return "符号分类操作只支持当前地图中的矢量要素图层。";
                if (string.IsNullOrWhiteSpace(fieldName) || !_featureLayerFields.TryGetValue(layerName, out var fields) || !fields.Contains(fieldName, StringComparer.OrdinalIgnoreCase)) return "分类字段不属于目标图层或无法读取，请刷新上下文后选择有效字段。";
            }
            if (actionId == "layer.open_attribute_table" && !_featureLayers.Contains(layerName, StringComparer.OrdinalIgnoreCase)) return "属性表操作只支持当前地图中的矢量要素图层。";
            if (actionId is "layer.rename" or "layer.create_group" or "map.bookmark_create" or "map.rename" or "layout.create")
            {
                if (string.IsNullOrWhiteSpace(newLayerName)) return "新名称不能为空。";
                if (actionId == "layer.rename" && _layers.Any(name => string.Equals(name, newLayerName.Trim(), StringComparison.OrdinalIgnoreCase) && !string.Equals(name, layerName, StringComparison.OrdinalIgnoreCase))) return "当前地图中已有同名图层，请选择其他名称。";
                if (actionId == "map.bookmark_create" && _bookmarks.Contains(newLayerName.Trim(), StringComparer.OrdinalIgnoreCase)) return "当前地图中已有同名书签，请选择其他名称。";
                if (actionId == "layout.create" && _layoutNames.Contains(newLayerName.Trim(), StringComparer.OrdinalIgnoreCase)) return "当前工程中已有同名布局，请更换名称。";
            }
            if (actionId == "layout.create" && string.IsNullOrWhiteSpace(_mapName)) return "当前工程没有活动地图，无法创建包含地图框的版面。";
            if (actionId == "map.bookmark_remove" && !_bookmarks.Contains(Arg("bookmark_name"), StringComparer.OrdinalIgnoreCase)) return "目标书签不在当前地图中。";
            if (actionId == "layer.add_data" && !string.IsNullOrWhiteSpace(filePath) && !File.Exists(filePath)) return "指定的数据文件不存在，请检查路径或确认后通过文件选择器重新选择。";
            if (actionId == "layer.select_by_attribute")
            {
                if (string.IsNullOrWhiteSpace(whereClause)) return "属性条件不能为空，请提供 SQL 条件表达式。";
                if (whereClause.Contains(';') || whereClause.Contains("--", StringComparison.Ordinal) || whereClause.Contains("/*", StringComparison.Ordinal) || whereClause.Contains("*/", StringComparison.Ordinal)) return "属性条件包含不允许的语句分隔符或注释。";
                if (System.Text.RegularExpressions.Regex.IsMatch(whereClause, @"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|GRANT|REVOKE)\b", System.Text.RegularExpressions.RegexOptions.IgnoreCase)) return "这里只允许用于要素筛选的查询条件，不能包含数据修改语句。";
            }
            if (actionId == "layer.select_by_attribute" && selectionModeText is not ("" or "New" or "Add" or "Subtract" or "And")) return "选择合并方式仅支持 New、Add、Subtract 或 And。";
            if (actionId == "map.zoom_to_extent")
            {
                if (!double.TryParse(xminText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var xmin)
                    || !double.TryParse(yminText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var ymin)
                    || !double.TryParse(xmaxText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var xmax)
                    || !double.TryParse(ymaxText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var ymax)
                    || !int.TryParse(wkidText, out var wkid) || wkid <= 0 || xmin >= xmax || ymin >= ymax)
                    return "缩放范围须提供有效的 xmin、ymin、xmax、ymax 和正整数 WKID。";
            }
            if (actionId == "layer.set_point_size" && (!double.TryParse(symbolSizeText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var symbolSize) || symbolSize is < 0.1 or > 100)) return "点标记大小须为 0.1 到 100 磅。";
            if (actionId == "project.open_map" && !_mapNames.Contains(mapName, StringComparer.OrdinalIgnoreCase)) return "目标地图不在当前工程中，请刷新工程上下文后再试。";
            if (actionId == "layout.add_text")
            {
                if (string.IsNullOrWhiteSpace(layoutName) || !_layoutNames.Contains(layoutName, StringComparer.OrdinalIgnoreCase)) return "目标布局不在当前工程中。";
                if (string.IsNullOrWhiteSpace(elementName) || string.IsNullOrWhiteSpace(text)) return "请提供文字元素名称和文字内容。";
                if (!double.TryParse(xText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var x) || !double.TryParse(yText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var y)) return "布局文字的 X、Y 页面坐标必须是有效数字。";
                if (!double.TryParse(fontSizeText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var fontSize) || fontSize is < 6 or > 96) return "文字字号须为 6 到 96 磅。";
            }
            if (actionId == "layer.move" && (!int.TryParse(positionText, out var position) || position < -1)) return "目录位置必须是大于等于 0 的序号，或 -1（移至底部）。";
            if (actionId == "layer.set_transparency" && (!double.TryParse(transparencyText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var transparency) || transparency is < 0 or > 100)) return "透明度必须是 0 到 100 之间的数值。";
            if (actionId == "layer.set_color" && ParseSymbolColor() is null) return "颜色请使用颜色名称或 #RRGGBB 格式。";
            if (actionId == "layer.set_polygon_symbol")
            {
                var fillColorText = Arg("fill_color");
                var outlineColorText = Arg("outline_color");
                var outlineWidthText = Arg("outline_width");
                try { if (!string.IsNullOrWhiteSpace(fillColorText) && System.Windows.Media.ColorConverter.ConvertFromString(fillColorText) is not System.Windows.Media.Color) return "填充颜色请使用颜色名称或 #RRGGBB 格式。"; }
                catch (FormatException) { return "填充颜色请使用颜色名称或 #RRGGBB 格式。"; }
                try { if (!string.IsNullOrWhiteSpace(outlineColorText) && System.Windows.Media.ColorConverter.ConvertFromString(outlineColorText) is not System.Windows.Media.Color) return "轮廓颜色请使用颜色名称或 #RRGGBB 格式。"; }
                catch (FormatException) { return "轮廓颜色请使用颜色名称或 #RRGGBB 格式。"; }
                if (!string.IsNullOrWhiteSpace(outlineWidthText) && (!double.TryParse(outlineWidthText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var outlineWidth) || outlineWidth is < 0.1 or > 20)) return "轮廓宽度必须为 0.1 到 20 磅。";
                var hasFillVisibility = arguments.TryGetProperty("fill_visible", out var fillVisibleValue) && fillVisibleValue.ValueKind is JsonValueKind.True or JsonValueKind.False;
                if (string.IsNullOrWhiteSpace(fillColorText) && string.IsNullOrWhiteSpace(outlineColorText) && string.IsNullOrWhiteSpace(outlineWidthText) && !hasFillVisibility) return "请至少指定填充颜色、填充显示状态、轮廓颜色或轮廓宽度。";
            }
            if (actionId == "layer.set_outline_color" && ParseSymbolColor() is null) return "边线颜色请使用颜色名称或 #RRGGBB 格式。";
            if (actionId == "layer.set_line_width" && (!double.TryParse(valueText, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var lineWidth) || lineWidth is < 0.1 or > 20)) return "线宽必须为 0.1 到 20 磅。";
            if (actionId is "layer.set_category_color" or "layer.set_class_color")
            {
                if (ParseSymbolColor() is null) return "颜色请使用颜色名称或 #RRGGBB 格式。";
                if (string.IsNullOrWhiteSpace(actionId == "layer.set_category_color" ? categoryValue : classValue)) return "请指定要修改的分类值或分级标签。";
            }
            if (actionId == "layer.renderer_graduated_colors" && !string.IsNullOrWhiteSpace(classCountText) && (!int.TryParse(classCountText, out var classCount) || classCount is < 2 or > 12)) return "分级数量必须为 2 到 12。";
            if (actionId == "layer.renderer_graduated_colors" && !string.IsNullOrWhiteSpace(classificationMethodText) && classificationMethodText is not ("NaturalBreaks" or "Quantile" or "EqualInterval" or "GeometricalInterval" or "StandardDeviation")) return "分级方法不受支持，请选择自然断点、分位数、等间隔、几何间隔或标准差。";
            if (actionId == "map.zoom_to_bookmark")
                return _bookmarks.Contains(Arg("bookmark_name"), StringComparer.OrdinalIgnoreCase) ? null : "目标书签不在当前地图中，请刷新工程上下文后重试。";
            if (actionId is "layout.open" or "layout.export_pdf" or "layout.set_text" or "layout.set_element_visibility" or "layout.add_legend" or "layout.add_scale_bar" or "layout.add_north_arrow")
            {
                if (!_layoutNames.Contains(layoutName, StringComparer.OrdinalIgnoreCase)) return "目标布局不在当前工程中，请刷新工程上下文后重试。";
                if (actionId is "layout.set_text" or "layout.set_element_visibility")
                {
                    if (!_layoutTextElements.TryGetValue(layoutName, out var elements) || !elements.Contains(elementName, StringComparer.OrdinalIgnoreCase)) return "目标布局元素不在当前工程中，请刷新工程上下文后重试。";
                    if (actionId == "layout.set_text" && string.IsNullOrWhiteSpace(text)) return "布局替换文字为空，请重新描述要写入的内容。";
                }
            }
            return null;
        }
        var confirmation = CreateInlineConfirmation("ArcGIS Pro 操作计划", description, summary, details, ValidateAction);
        MessageStack.Children.Add(confirmation.Card);
        ConversationScroll.ScrollToEnd();
        if (!await WaitForMcpConfirmation(confirmation, mcpOperationId))
        {
            var expired = _activeMcpCancelState == "expired";
            var canceled = expired ? "确认等待已过期，该 Pro 操作没有执行。" : "已取消该 Pro 操作，工程状态未改变。";
            await SaveSessionMessage("assistant", canceled);
            await FinishActionTask(false, canceled, error: expired ? "确认等待超时" : "用户取消操作", stateOverride: expired ? "已过期" : "已取消");
            AddMessage("小鱼智能", canceled);
            return true;
        }

        if (!await UpdateMcpOperationState(mcpOperationId, "running", "用户已确认，ArcGIS Pro 正在执行操作。"))
        {
            AddMessage("小鱼智能", "该操作已取消、过期或状态已变化，没有执行修改。");
            return true;
        }
        var executionCard = AddExecutionCard(description, "检查当前工程对象", "执行 ArcGIS Pro 原生操作", "记录结果并同步任务状态");
        UndoCapture? undoCapture = null;
        try
        {
            undoCapture = await PrepareUndoCapture(taskId, actionId, layerName, layoutName, elementName);
            string result;
            string outputPath = "";
            switch (actionId)
            {
                case "map.zoom_full":
                    if (MapView.Active == null) throw new InvalidOperationException("当前没有打开的地图视图。");
                    await MapView.Active.ZoomToFullExtentAsync(TimeSpan.FromSeconds(1.2));
                    result = "已将当前地图缩放到完整范围。";
                    break;
                case "map.zoom_in":
                    if (MapView.Active == null) throw new InvalidOperationException("当前没有打开的地图视图。");
                    await MapView.Active.ZoomInFixedAsync(TimeSpan.FromMilliseconds(500));
                    result = "地图已放大一级。";
                    break;
                case "map.zoom_out":
                    if (MapView.Active == null) throw new InvalidOperationException("当前没有打开的地图视图。");
                    await MapView.Active.ZoomOutFixedAsync(TimeSpan.FromMilliseconds(500));
                    result = "地图已缩小一级。";
                    break;
                case "map.zoom_to_layer":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer == null) throw new InvalidOperationException($"当前地图中找不到图层「{layerName}」。");
                    var view = MapView.Active ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    await view.ZoomToAsync(layer, false, TimeSpan.FromSeconds(1.2), true);
                    result = $"已缩放到图层「{layerName}」的范围。";
                    break;
                }
                case "map.zoom_to_extent":
                {
                    var xmin = double.Parse(xminText, System.Globalization.CultureInfo.InvariantCulture);
                    var ymin = double.Parse(yminText, System.Globalization.CultureInfo.InvariantCulture);
                    var xmax = double.Parse(xmaxText, System.Globalization.CultureInfo.InvariantCulture);
                    var ymax = double.Parse(ymaxText, System.Globalization.CultureInfo.InvariantCulture);
                    var wkid = int.Parse(wkidText, System.Globalization.CultureInfo.InvariantCulture);
                    var spatialReference = SpatialReferenceBuilder.CreateSpatialReference(wkid);
                    var extent = EnvelopeBuilderEx.CreateEnvelope(xmin, ymin, xmax, ymax, spatialReference);
                    var view = MapView.Active ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    await view.ZoomToAsync(extent, TimeSpan.FromSeconds(1.2), true);
                    result = $"已按 WKID {wkid} 定位到指定坐标范围。";
                    break;
                }
                case "map.zoom_to_bookmark":
                {
                    var bookmarkName = Arg("bookmark_name");
                    var bookmark = await QueuedTask.Run(() => MapView.Active?.Map.GetBookmarks().FirstOrDefault(item => string.Equals(item.Name, bookmarkName, StringComparison.OrdinalIgnoreCase)));
                    if (bookmark == null) throw new InvalidOperationException($"当前地图中找不到书签「{bookmarkName}」。");
                    var view = MapView.Active ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    await view.ZoomToAsync(bookmark, TimeSpan.FromSeconds(1.2));
                    result = $"已定位到书签「{bookmarkName}」。";
                    break;
                }
                case "map.bookmark_create":
                {
                    var view = MapView.Active ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    var map = view.Map;
                    await QueuedTask.Run(() => map.AddBookmark(view, newLayerName.Trim()));
                    result = $"已将当前地图范围保存为书签「{newLayerName.Trim()}」。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "map.bookmark_remove":
                {
                    var map = MapView.Active?.Map ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    var bookmarkName = Arg("bookmark_name");
                    var bookmark = await QueuedTask.Run(() => map.GetBookmarks().FirstOrDefault(item => string.Equals(item.Name, bookmarkName, StringComparison.OrdinalIgnoreCase)));
                    if (bookmark == null) throw new InvalidOperationException($"当前地图中找不到书签「{bookmarkName}」。");
                    await QueuedTask.Run(() => map.RemoveBookmark(bookmark));
                    result = $"书签「{bookmarkName}」已从当前地图移除。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "map.rename":
                {
                    var map = MapView.Active?.Map ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    await QueuedTask.Run(() => map.SetName(newLayerName.Trim()));
                    result = $"当前地图已重命名为「{newLayerName.Trim()}」。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "map.zoom_selected":
                    if (MapView.Active == null) throw new InvalidOperationException("当前没有打开的地图视图。");
                    await MapView.Active.ZoomToSelectedAsync(TimeSpan.FromSeconds(1.2), true);
                    result = "已缩放到当前已选要素。";
                    break;
                case "layer.set_visibility":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer == null) throw new InvalidOperationException($"当前地图中找不到图层「{layerName}」。");
                    await QueuedTask.Run(() => layer.SetVisibility(visible));
                    result = $"图层「{layerName}」现在{(visible ? "可见" : "隐藏")}。";
                    await SyncContext();
                    break;
                }
                case "layer.select":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer == null) throw new InvalidOperationException($"当前地图中找不到图层「{layerName}」。");
                    var view = MapView.Active ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    view.SelectLayers(new[] { layer });
                    result = $"已在内容列表中选中图层「{layerName}」。";
                    break;
                }
                case "layer.select_by_attribute":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not BasicFeatureLayer featureLayer) throw new InvalidOperationException("目标图层不支持属性选择。");
                    var selectedCount = await QueuedTask.Run(() =>
                    {
                        var query = new QueryFilter { WhereClause = whereClause };
                        var combination = string.IsNullOrWhiteSpace(selectionModeText) ? SelectionCombinationMethod.New : Enum.Parse<SelectionCombinationMethod>(selectionModeText, true);
                        featureLayer.Select(query, combination, null, null, null);
                        return featureLayer.SelectionCount;
                    });
                    result = $"已按属性条件从图层「{layerName}」选择 {selectedCount:N0} 个要素。合并方式：{(string.IsNullOrWhiteSpace(selectionModeText) ? "New" : selectionModeText)}。条件：{whereClause}";
                    break;
                }
                case "layer.open_attribute_table":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not MapMember mapMember || MapView.Active == null) throw new InvalidOperationException("目标图层没有可打开的属性表，或当前没有活动地图视图。");
                    FrameworkApplication.Panes.OpenTablePane(mapMember, TableViewMode.eAllRecords);
                    result = $"已打开图层「{layerName}」的属性表。";
                    break;
                }
                case "layer.rename":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer == null) throw new InvalidOperationException($"当前地图中找不到图层「{layerName}」。");
                    await QueuedTask.Run(() => layer.SetName(newLayerName.Trim()));
                    result = $"图层「{layerName}」已重命名为「{newLayerName.Trim()}」。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.remove":
                {
                    var layer = await FindActiveLayer(layerName);
                    var map = MapView.Active?.Map ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    if (layer == null) throw new InvalidOperationException($"当前地图中找不到图层「{layerName}」。");
                    await QueuedTask.Run(() =>
                    {
                        if (!map.CanRemoveLayer(layer)) throw new InvalidOperationException("ArcGIS Pro 当前不允许移除此图层。");
                        map.RemoveLayer(layer);
                    });
                    result = $"图层「{layerName}」已从当前地图移除，源数据文件未删除。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.move":
                {
                    var layer = await FindActiveLayer(layerName);
                    var map = MapView.Active?.Map ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    if (layer == null) throw new InvalidOperationException($"当前地图中找不到图层「{layerName}」。");
                    var position = int.Parse(positionText, System.Globalization.CultureInfo.InvariantCulture);
                    await QueuedTask.Run(() => map.MoveLayer(layer, position));
                    result = position < 0 ? $"图层「{layerName}」已移至绘制顺序底部。" : $"图层「{layerName}」已移至绘制顺序第 {position + 1} 位。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_transparency":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer == null) throw new InvalidOperationException($"当前地图中找不到图层「{layerName}」。");
                    var transparency = double.Parse(transparencyText, System.Globalization.CultureInfo.InvariantCulture);
                    await QueuedTask.Run(() => layer.SetTransparency(transparency));
                    result = $"图层「{layerName}」透明度已设置为 {transparency:0.##}%。";
                    break;
                }
                case "layer.set_color":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("当前仅支持修改矢量要素图层的符号颜色。栅格、场景和服务图层需要使用对应的符号系统操作。");
                    var mediaColor = ParseSymbolColor() ?? throw new InvalidOperationException("颜色格式无效，请使用颜色名称或 #RRGGBB 格式。");
                    await QueuedTask.Run(() =>
                    {
                        var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default) as ArcGIS.Core.CIM.CIMSimpleRenderer
                            ?? throw new InvalidOperationException("该图层使用分类或复杂符号系统。为避免覆盖分类样式，当前只修改简单符号系统。");
                        var symbol = renderer.Symbol?.Symbol ?? throw new InvalidOperationException("未能读取图层符号。");
                        symbol.SetColor(ColorFactory.Instance.CreateColor(mediaColor));
                        featureLayer.SetRenderer(renderer);
                    });
                    result = $"图层「{layerName}」符号颜色已改为 {colorText}。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_point_size":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer || featureLayer.ShapeType is not (ArcGIS.Core.CIM.esriGeometryType.esriGeometryPoint or ArcGIS.Core.CIM.esriGeometryType.esriGeometryMultipoint))
                        throw new InvalidOperationException("标记大小编辑仅适用于矢量点图层。");
                    var size = double.Parse(symbolSizeText, System.Globalization.CultureInfo.InvariantCulture);
                    await QueuedTask.Run(() =>
                    {
                        var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default)
                            ?? throw new InvalidOperationException("未能读取图层当前符号系统。");
                        IEnumerable<ArcGIS.Core.CIM.CIMSymbol> symbols = renderer switch
                        {
                            ArcGIS.Core.CIM.CIMSimpleRenderer simple => simple.Symbol?.Symbol is { } symbol ? new[] { symbol } : Array.Empty<ArcGIS.Core.CIM.CIMSymbol>(),
                            ArcGIS.Core.CIM.CIMUniqueValueRenderer unique => unique.Groups.SelectMany(group => group.Classes).Where(item => item.Symbol?.Symbol != null).Select(item => item.Symbol!.Symbol),
                            ArcGIS.Core.CIM.CIMClassBreaksRenderer breaks => breaks.Breaks.Where(item => item.Symbol?.Symbol != null).Select(item => item.Symbol!.Symbol),
                            _ => throw new InvalidOperationException("当前渲染器类型暂不支持点标记大小编辑。")
                        };
                        var pointSymbols = symbols.OfType<ArcGIS.Core.CIM.CIMPointSymbol>().ToArray();
                        if (pointSymbols.Length == 0) throw new InvalidOperationException("当前渲染器没有可编辑的点标记符号。");
                        foreach (var pointSymbol in pointSymbols) pointSymbol.SetSize(size);
                        featureLayer.SetRenderer(renderer);
                    });
                    result = $"已将点图层「{layerName}」的标记大小设为 {size:0.##} 磅，并应用到所有分类符号。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_polygon_symbol":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer || featureLayer.ShapeType != ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolygon)
                        throw new InvalidOperationException("填充和轮廓编辑仅适用于矢量面图层。");
                    var fillColorText = Arg("fill_color");
                    var outlineColorText = Arg("outline_color");
                    var outlineWidthText = Arg("outline_width");
                    var hasFillVisibility = arguments.TryGetProperty("fill_visible", out var fillVisibleValue) && fillVisibleValue.ValueKind is JsonValueKind.True or JsonValueKind.False;
                    var fillVisible = !hasFillVisibility || fillVisibleValue.GetBoolean();
                    var fillColor = string.IsNullOrWhiteSpace(fillColorText) ? (System.Windows.Media.Color?)null : System.Windows.Media.ColorConverter.ConvertFromString(fillColorText) is System.Windows.Media.Color parsedFill ? parsedFill : null;
                    var outlineColor = string.IsNullOrWhiteSpace(outlineColorText) ? (System.Windows.Media.Color?)null : System.Windows.Media.ColorConverter.ConvertFromString(outlineColorText) is System.Windows.Media.Color parsedOutline ? parsedOutline : null;
                    var outlineWidth = string.IsNullOrWhiteSpace(outlineWidthText) ? (double?)null : double.Parse(outlineWidthText, System.Globalization.CultureInfo.InvariantCulture);
                    await QueuedTask.Run(() =>
                    {
                        var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default)
                            ?? throw new InvalidOperationException("未能读取图层当前符号系统。");
                        IEnumerable<ArcGIS.Core.CIM.CIMSymbol> symbols = renderer switch
                        {
                            ArcGIS.Core.CIM.CIMSimpleRenderer simple => simple.Symbol?.Symbol is { } symbol ? new[] { symbol } : Array.Empty<ArcGIS.Core.CIM.CIMSymbol>(),
                            ArcGIS.Core.CIM.CIMUniqueValueRenderer unique => unique.Groups.SelectMany(group => group.Classes).Where(item => item.Symbol?.Symbol != null).Select(item => item.Symbol!.Symbol),
                            ArcGIS.Core.CIM.CIMClassBreaksRenderer breaks => breaks.Breaks.Where(item => item.Symbol?.Symbol != null).Select(item => item.Symbol!.Symbol),
                            _ => throw new InvalidOperationException("此渲染器类型暂不支持自动编辑。当前符号系统保持不变。")
                        };
                        var polygonSymbols = symbols.OfType<ArcGIS.Core.CIM.CIMPolygonSymbol>().ToArray();
                        if (polygonSymbols.Length == 0) throw new InvalidOperationException("当前渲染器中没有可编辑的面符号。");
                        // 先检查所有类别的符号层，再统一修改，避免遇到不支持的分类时只改了一部分。
                        foreach (var polygonSymbol in polygonSymbols)
                        {
                            if ((fillColor.HasValue || hasFillVisibility) && !polygonSymbol.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidFill>().Any()) throw new InvalidOperationException("至少一个类别使用非纯色填充；为保留整个渲染器原样，本次没有应用更改。");
                            if ((outlineColor.HasValue || outlineWidth.HasValue) && !polygonSymbol.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidStroke>().Any()) throw new InvalidOperationException("至少一个类别没有纯色轮廓；为保留整个渲染器原样，本次没有应用更改。");
                        }
                        foreach (var polygonSymbol in polygonSymbols)
                        {
                            var fills = polygonSymbol.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidFill>().ToArray();
                            var strokes = polygonSymbol.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidStroke>().ToArray();
                            foreach (var fill in fills)
                            {
                                if (fillColor.HasValue) fill.Color = ColorFactory.Instance.CreateColor(fillColor.Value);
                                if (hasFillVisibility) fill.Enable = fillVisible;
                            }
                            foreach (var stroke in strokes)
                            {
                                if (outlineColor.HasValue) stroke.Color = ColorFactory.Instance.CreateColor(outlineColor.Value);
                                if (outlineWidth.HasValue) stroke.Width = outlineWidth.Value;
                            }
                        }
                        featureLayer.SetRenderer(renderer);
                    });
                    var changes = new List<string>();
                    if (!string.IsNullOrWhiteSpace(fillColorText)) changes.Add($"填充色 {fillColorText}");
                    if (hasFillVisibility) changes.Add(fillVisible ? "启用填充" : "关闭填充");
                    if (!string.IsNullOrWhiteSpace(outlineColorText)) changes.Add($"轮廓色 {outlineColorText}");
                    if (outlineWidth.HasValue) changes.Add($"轮廓宽度 {outlineWidth.Value:0.##} 磅");
                    result = $"面图层「{layerName}」符号已更新：{string.Join("、", changes)}。已保留当前渲染分类并更新其中的面符号。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_outline_color":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("当前操作只支持矢量面图层。");
                    var mediaColor = ParseSymbolColor() ?? throw new InvalidOperationException("边线颜色格式无效。");
                    await QueuedTask.Run(() =>
                    {
                        var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default) as ArcGIS.Core.CIM.CIMSimpleRenderer
                            ?? throw new InvalidOperationException("该图层使用分类或复杂符号系统；为避免破坏分类样式，本操作只修改简单面符号。");
                        if (renderer.Symbol?.Symbol is not ArcGIS.Core.CIM.CIMPolygonSymbol polygonSymbol)
                            throw new InvalidOperationException("目标图层的简单符号不是面符号。");
                        var strokes = polygonSymbol.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidStroke>().ToArray();
                        if (strokes.Length == 0) throw new InvalidOperationException("该面符号没有可编辑的实线边线。");
                        foreach (var stroke in strokes) stroke.Color = ColorFactory.Instance.CreateColor(mediaColor);
                        featureLayer.SetRenderer(renderer);
                    });
                    result = $"图层「{layerName}」面边线颜色已改为 {colorText}。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_line_width":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("当前操作只支持矢量线图层。");
                    var lineWidth = double.Parse(valueText, System.Globalization.CultureInfo.InvariantCulture);
                    await QueuedTask.Run(() =>
                    {
                        var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default) as ArcGIS.Core.CIM.CIMSimpleRenderer
                            ?? throw new InvalidOperationException("该图层使用分类或复杂符号系统；为避免覆盖分类样式，本操作只修改简单线符号。");
                        if (renderer.Symbol?.Symbol is not ArcGIS.Core.CIM.CIMLineSymbol lineSymbol)
                            throw new InvalidOperationException("目标图层的简单符号不是线符号。");
                        var strokes = lineSymbol.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidStroke>().ToArray();
                        if (strokes.Length == 0) throw new InvalidOperationException("该线符号没有可编辑的实线符号层。");
                        foreach (var stroke in strokes) stroke.Width = lineWidth;
                        featureLayer.SetRenderer(renderer);
                    });
                    result = $"图层「{layerName}」线宽已设置为 {lineWidth:0.##} 磅。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.renderer_unique_values":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("唯一值分类只支持矢量要素图层。");
                    await QueuedTask.Run(() =>
                    {
                        var baseColor = ColorFactory.Instance.BlueRGB;
                        var symbolTemplate = featureLayer.ShapeType switch
                        {
                            ArcGIS.Core.CIM.esriGeometryType.esriGeometryPoint or ArcGIS.Core.CIM.esriGeometryType.esriGeometryMultipoint => SymbolFactory.Instance.ConstructPointSymbol(baseColor, 4).MakeSymbolReference(),
                            ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolyline => SymbolFactory.Instance.ConstructLineSymbol(baseColor, 1.2).MakeSymbolReference(),
                            ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolygon => SymbolFactory.Instance.ConstructPolygonSymbol(baseColor, SimpleFillStyle.Solid).MakeSymbolReference(),
                            _ => throw new InvalidOperationException("该几何类型暂不支持唯一值分类。")
                        };
                        var definition = new UniqueValueRendererDefinition
                        {
                            ValueFields = new List<string> { fieldName },
                            SymbolTemplate = symbolTemplate,
                            DefaultSymbol = symbolTemplate,
                            UseDefaultSymbol = true,
                            ValuesLimit = 50
                        };
                        if (!featureLayer.CanCreateRenderer(definition)) throw new InvalidOperationException("ArcGIS Pro 无法基于该字段为此图层创建唯一值分类。");
                        featureLayer.SetRenderer(featureLayer.CreateRenderer(definition));
                    });
                    result = $"已按字段「{fieldName}」为图层「{layerName}」创建唯一值分类，最多展示 50 个类别，其余值使用默认符号。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.renderer_graduated_colors":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("分级颜色只支持矢量要素图层。");
                    var classCount = string.IsNullOrWhiteSpace(classCountText) ? 5 : int.Parse(classCountText, System.Globalization.CultureInfo.InvariantCulture);
                    var methodName = string.IsNullOrWhiteSpace(classificationMethodText) ? "NaturalBreaks" : classificationMethodText;
                    if (!Enum.TryParse<ArcGIS.Core.CIM.ClassificationMethod>(methodName, true, out var classificationMethod)) throw new InvalidOperationException("分级方法无效。");
                    await QueuedTask.Run(() =>
                    {
                        var definition = new GraduatedColorsRendererDefinition
                        {
                            ClassificationField = fieldName,
                            ClassificationMethod = classificationMethod,
                            BreakCount = classCount
                        };
                        if (!featureLayer.CanCreateRenderer(definition)) throw new InvalidOperationException("ArcGIS Pro 无法基于该字段创建分级颜色。请确认字段为数值型，并且图层几何类型受支持。");
                        featureLayer.SetRenderer(featureLayer.CreateRenderer(definition));
                    });
                    result = $"已按字段「{fieldName}」创建 {classCount} 级分级颜色，分类方法：{methodName}。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_category_color":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("类别颜色只支持矢量要素图层。");
                    var mediaColor = ParseSymbolColor() ?? throw new InvalidOperationException("颜色格式无效。");
                    await QueuedTask.Run(() =>
                    {
                        var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default) as ArcGIS.Core.CIM.CIMUniqueValueRenderer
                            ?? throw new InvalidOperationException("该图层当前不是唯一值分类渲染。请先创建唯一值分类。");
                        var category = renderer.Groups.SelectMany(group => group.Classes)
                            .FirstOrDefault(item => item.Values.Any(value => value.FieldValues.Contains(categoryValue, StringComparer.OrdinalIgnoreCase)));
                        if (category?.Symbol?.Symbol == null) throw new InvalidOperationException($"唯一值分类中找不到类别「{categoryValue}」。");
                        category.Symbol.Symbol.SetColor(ColorFactory.Instance.CreateColor(mediaColor));
                        featureLayer.SetRenderer(renderer);
                    });
                    result = $"已将图层「{layerName}」中类别「{categoryValue}」的符号颜色改为 {colorText}。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_class_color":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("分级颜色操作只支持矢量要素图层。");
                    var mediaColor = ParseSymbolColor() ?? throw new InvalidOperationException("颜色格式无效。");
                    await QueuedTask.Run(() =>
                    {
                        var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default) as ArcGIS.Core.CIM.CIMClassBreaksRenderer
                            ?? throw new InvalidOperationException("该图层当前不是分级渲染。请先创建分级颜色。");
                        var classBreak = renderer.Breaks.FirstOrDefault(item =>
                            string.Equals(item.Label, classValue, StringComparison.OrdinalIgnoreCase)
                            || string.Equals(item.UpperBound.ToString("R", System.Globalization.CultureInfo.InvariantCulture), classValue, StringComparison.OrdinalIgnoreCase));
                        if (classBreak?.Symbol == null) throw new InvalidOperationException($"分级渲染中找不到标签或上限值「{classValue}」。");
                        classBreak.Symbol.Symbol.SetColor(ColorFactory.Instance.CreateColor(mediaColor));
                        featureLayer.SetRenderer(renderer);
                    });
                    result = $"已将图层「{layerName}」分级「{classValue}」的颜色改为 {colorText}。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.set_labels":
                {
                    var layer = await FindActiveLayer(layerName);
                    if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("当前仅支持矢量要素图层的标注开关。");
                    await QueuedTask.Run(() => featureLayer.SetLabelVisibility(visible));
                    result = $"图层「{layerName}」标注已{(visible ? "开启" : "关闭")}。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.create_group":
                {
                    var map = MapView.Active?.Map ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    await QueuedTask.Run(() => LayerFactory.Instance.CreateGroupLayer(map, 0, newLayerName.Trim()));
                    result = $"已在当前地图目录顶部创建分组「{newLayerName.Trim()}」。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layer.add_data":
                {
                    var selectedPath = filePath;
                    if (string.IsNullOrWhiteSpace(selectedPath))
                    {
                        var dialog = new OpenFileDialog
                        {
                            Title = "选择要添加到当前地图的数据",
                            Filter = "GIS 数据和图层包|*.shp;*.tif;*.tiff;*.img;*.gpkg;*.geojson;*.json;*.csv;*.lyrx;*.lpkx|所有文件|*.*",
                            CheckFileExists = true,
                            Multiselect = false
                        };
                        if (dialog.ShowDialog(Application.Current.MainWindow) != true)
                        {
                            const string canceledAdd = "已取消添加数据。";
                            executionCard.Children.Clear();
                            executionCard.Children.Add(new TextBlock { Text = "⏹  " + canceledAdd, TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Color.FromRgb(112, 131, 157)) });
                            await SaveSessionMessage("assistant", canceledAdd);
                            await FinishActionTask( false, canceledAdd, error: "用户取消添加数据");
                            AddMessage("小鱼智能", canceledAdd);
                            return true;
                        }
                        selectedPath = dialog.FileName;
                    }
                    var path = Path.GetFullPath(selectedPath);
                    var map = MapView.Active?.Map ?? throw new InvalidOperationException("当前没有打开的地图视图。");
                    await QueuedTask.Run(() => LayerFactory.Instance.CreateLayer(new Uri(path), map, 0, ""));
                    result = $"数据已添加到当前地图：{Path.GetFileName(path)}";
                    outputPath = path;
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "selection.clear":
                    await QueuedTask.Run(() => MapView.Active?.Map.ClearSelection());
                    result = "已清除当前地图中的要素选择。";
                    break;
                case "layout.list":
                    result = _layoutNames.Length == 0 ? "当前工程还没有布局。" : "当前工程布局：\n· " + string.Join("\n· ", _layoutNames);
                    break;
                case "layout.add_text":
                {
                    var layout = await FindLayout(layoutName);
                    if (layout == null) throw new InvalidOperationException($"当前工程中找不到布局「{layoutName}」。");
                    var x = double.Parse(xText, System.Globalization.CultureInfo.InvariantCulture);
                    var y = double.Parse(yText, System.Globalization.CultureInfo.InvariantCulture);
                    var fontSize = double.Parse(fontSizeText, System.Globalization.CultureInfo.InvariantCulture);
                    await QueuedTask.Run(() =>
                    {
                        if (layout.FindElement(elementName) != null) throw new InvalidOperationException($"布局中已存在名为「{elementName}」的元素，请使用其他名称。");
                        var page = layout.GetDefinition().Page;
                        if (x < 0 || y < 0 || x > page.Width || y > page.Height) throw new InvalidOperationException($"文字坐标超出页面范围（页面为 {page.Width:0.##} × {page.Height:0.##} 英寸）。");
                        var anchor = MapPointBuilderEx.CreateMapPoint(x, y, null);
                        var symbol = SymbolFactory.Instance.ConstructTextSymbol(ColorFactory.Instance.BlackRGB, fontSize, "Microsoft YaHei");
                        ElementFactory.Instance.CreateTextGraphicElement(layout, TextType.PointText, anchor, symbol, text, elementName, false, null);
                    });
                    result = $"已向布局「{layoutName}」添加文字元素「{elementName}」。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layout.create":
                {
                    var title = string.IsNullOrWhiteSpace(text) ? newLayerName.Trim() : text.Trim();
                    var map = MapView.Active?.Map ?? throw new InvalidOperationException("当前没有活动地图，请先打开一幅地图再创建版面。");
                    var layout = await QueuedTask.Run(() =>
                    {
                        var created = LayoutFactory.Instance.CreateLayout(11.7, 8.3, LinearUnit.Inches, false, 0.25)
                            ?? throw new InvalidOperationException("ArcGIS Pro 未能创建布局对象。");
                        created.SetName(newLayerName.Trim());
                        var titleAnchor = MapPointBuilderEx.CreateMapPoint(0.65, 7.85, null);
                        var mapBounds = EnvelopeBuilderEx.CreateEnvelope(0.55, 0.55, 11.15, 7.45, null);
                        var titleSymbol = SymbolFactory.Instance.ConstructTextSymbol(ColorFactory.Instance.BlackRGB, 22, "Microsoft YaHei");
                        ElementFactory.Instance.CreateTextGraphicElement(created, TextType.PointText, titleAnchor, titleSymbol, title, "地图标题", false, null);
                        ElementFactory.Instance.CreateMapFrameElement(created, mapBounds, map, "主地图框", false, null);
                        return created;
                    });
                    await FrameworkApplication.Panes.CreateLayoutPaneAsync(layout);
                    _layoutNames = _layoutNames.Append(newLayerName.Trim()).ToArray();
                    result = $"已创建并打开布局「{newLayerName.Trim()}」，其中包含当前地图和标题「{title}」。可继续添加图例、比例尺、指北针或导出 PDF。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layout.add_legend":
                case "layout.add_scale_bar":
                case "layout.add_north_arrow":
                {
                    var layout = await FindLayout(layoutName);
                    if (layout == null) throw new InvalidOperationException($"当前工程中找不到布局「{layoutName}」。");
                    var surroundLabel = actionId switch
                    {
                        "layout.add_legend" => "图例",
                        "layout.add_scale_bar" => "比例尺",
                        _ => "指北针"
                    };
                    await QueuedTask.Run(() =>
                    {
                        var mapFrame = layout.GetElementsAsFlattenedList().OfType<MapFrame>().FirstOrDefault()
                            ?? throw new InvalidOperationException("该布局没有地图框。请先创建包含地图的布局，再添加图例、比例尺或指北针。");
                        var page = layout.GetDefinition().Page;
                        var pageWidth = page.Width;
                        var pageHeight = page.Height;
                        var bounds = actionId switch
                        {
                            "layout.add_legend" => EnvelopeBuilderEx.CreateEnvelope(Math.Max(0.3, pageWidth - 3.0), 0.7, Math.Max(1.0, pageWidth - 0.45), Math.Min(pageHeight - 0.5, 3.8), null),
                            "layout.add_scale_bar" => EnvelopeBuilderEx.CreateEnvelope(0.7, 0.45, Math.Min(pageWidth - 0.5, 3.4), 0.9, null),
                            _ => EnvelopeBuilderEx.CreateEnvelope(Math.Max(0.5, pageWidth - 1.45), Math.Max(1.0, pageHeight - 1.65), pageWidth - 0.55, pageHeight - 0.45, null)
                        };
                        MapSurroundInfo info = actionId switch
                        {
                            "layout.add_legend" => new LegendInfo(),
                            "layout.add_scale_bar" => new ScaleBarInfo(),
                            _ => new NorthArrowInfo()
                        };
                        info.MapFrameName = mapFrame.Name;
                        ElementFactory.Instance.CreateMapSurroundElement(layout, bounds, info, surroundLabel, false, null);
                    });
                    result = $"已向布局「{layoutName}」添加{surroundLabel}。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "layout.open":
                {
                    var layout = await FindLayout(layoutName);
                    if (layout == null) throw new InvalidOperationException($"当前工程中找不到布局「{layoutName}」。");
                    var opened = FrameworkApplication.Panes.OfType<ILayoutPane>().FirstOrDefault(pane => pane.LayoutView?.Layout?.URI == layout.URI);
                    if (opened is Pane existingPane) existingPane.Activate();
                    else await FrameworkApplication.Panes.CreateLayoutPaneAsync(layout);
                    result = $"已打开布局「{layoutName}」。";
                    break;
                }
                case "layout.export_pdf":
                {
                    var layout = await FindLayout(layoutName);
                    if (layout == null) throw new InvalidOperationException($"当前工程中找不到布局「{layoutName}」。");
                    var save = new SaveFileDialog { Title = "选择布局 PDF 输出位置", Filter = "PDF 文件 (*.pdf)|*.pdf", FileName = SanitizeFeatureClassName(layoutName) + ".pdf", OverwritePrompt = true };
                    if (save.ShowDialog() != true)
                    {
                        const string canceledExport = "已取消 PDF 导出。";
                        executionCard.Children.Clear();
                        executionCard.Children.Add(new TextBlock { Text = "⏹  " + canceledExport, TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Color.FromRgb(112, 131, 157)) });
                        await SaveSessionMessage("assistant", canceledExport);
                        await FinishActionTask( false, canceledExport, error: "用户取消导出");
                        AddMessage("小鱼智能", canceledExport);
                        return true;
                    }
                    outputPath = save.FileName;
                    var pdf = new PDFFormat { OutputFileName = save.FileName, Resolution = 300 };
                    await QueuedTask.Run(() => layout.Export(pdf));
                    result = $"布局 PDF 已导出：{save.FileName}";
                    break;
                }
                case "layout.set_text":
                {
                    var layout = await FindLayout(layoutName);
                    if (layout == null) throw new InvalidOperationException($"当前工程中找不到布局「{layoutName}」。");
                    await QueuedTask.Run(() =>
                    {
                        var element = layout.FindElement(elementName) as TextElement ?? throw new InvalidOperationException($"布局中找不到文字元素「{elementName}」。");
                        var current = element.TextProperties;
                        var updated = new TextProperties(text, current.Font, current.FontSize, current.FontStyle);
                        element.SetTextProperties(updated);
                    });
                    result = $"已将布局「{layoutName}」中的「{elementName}」文字更新。";
                    break;
                }
                case "layout.set_element_visibility":
                {
                    var layout = await FindLayout(layoutName);
                    if (layout == null) throw new InvalidOperationException($"当前工程中找不到布局「{layoutName}」。");
                    await QueuedTask.Run(() =>
                    {
                        var element = layout.FindElement(elementName) ?? throw new InvalidOperationException($"布局中找不到元素「{elementName}」。");
                        element.SetVisible(visible);
                    });
                    result = $"布局元素「{elementName}」现在{(visible ? "可见" : "隐藏")}。";
                    break;
                }
                case "project.list_maps":
                    result = _mapNames.Length == 0 ? "当前工程没有地图。" : "当前工程地图：\n· " + string.Join("\n· ", _mapNames);
                    break;
                case "project.open_map":
                {
                    var mapProjectItem = await QueuedTask.Run(() => Project.Current?.GetItems<MapProjectItem>().FirstOrDefault(item => string.Equals(item.Name, mapName, StringComparison.OrdinalIgnoreCase)));
                    if (mapProjectItem == null) throw new InvalidOperationException($"当前工程中找不到地图「{mapName}」。");
                    var map = await QueuedTask.Run(() => mapProjectItem.GetMap());
                    await FrameworkApplication.Panes.CreateMapPaneAsync(map);
                    result = $"已在 ArcGIS Pro 中打开地图「{mapName}」。";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                case "project.save":
                    await (Project.Current ?? throw new InvalidOperationException("当前没有打开的 ArcGIS Pro 工程。" )).SaveAsync();
                    result = "当前 ArcGIS Pro 工程已保存。";
                    break;
                case "project.save_as":
                {
                    var currentProject = Project.Current ?? throw new InvalidOperationException("当前没有打开的 ArcGIS Pro 工程。");
                    var save = new SaveFileDialog { Title = "选择 ArcGIS Pro 工程另存位置", Filter = "ArcGIS Pro 工程 (*.aprx)|*.aprx", FileName = Path.GetFileName(currentProject.URI), AddExtension = true, DefaultExt = ".aprx", OverwritePrompt = true };
                    if (save.ShowDialog() != true)
                    {
                        const string canceledSave = "已取消工程另存为。";
                        executionCard.Children.Clear();
                        executionCard.Children.Add(new TextBlock { Text = "⏹  " + canceledSave, TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Color.FromRgb(112, 131, 157)) });
                        await SaveSessionMessage("assistant", canceledSave);
                        await FinishActionTask( false, canceledSave, error: "用户取消另存为");
                        AddMessage("小鱼智能", canceledSave);
                        return true;
                    }
                    await currentProject.SaveAsAsync(save.FileName, false);
                    outputPath = save.FileName;
                    result = $"当前工程已另存为：{save.FileName}";
                    await SyncContext(refreshDetails: true);
                    break;
                }
                default:
                    return false;
            }
            string? undoWarning = null;
            if (undoCapture != null)
            {
                var afterJson = await ReadUndoState(undoCapture);
                if (!await VerifyUndoRequestedValue(actionId, layerName, layoutName, elementName, arguments, undoCapture.BeforeJson, afterJson))
                    throw new InvalidOperationException("Pro 回读属性与请求不一致，操作结果未通过核验。");
                if (await CompleteUndoCapture(undoCapture, afterJson))
                    result += "\n已重新读取 Pro 属性并核验成功，可从本卡撤销上一步。";
                else
                    undoWarning = "Pro 回读核验成功，但撤销记录没有保存成功。";
            }
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = result });
            await SaveSessionMessage("assistant", result);
            await FinishActionTask( true, result, outputPath);
            CompleteExecutionCard(executionCard, "任务执行完成", string.IsNullOrWhiteSpace(outputPath) ? "操作结果" : "输出文件", string.IsNullOrWhiteSpace(outputPath) ? description : Path.GetFileName(outputPath), result);
            if (undoCapture != null && undoWarning == null) AddUndoEntryCard(undoCapture.TaskId, undoCapture.Description, executionCard);
            else if (undoWarning != null) executionCard.Children.Add(SelectableText("⚠  " + undoWarning, 10, false, new SolidColorBrush(Color.FromRgb(164, 104, 26)), new Thickness(0, 5, 0, 0)));
            AddMessage("小鱼智能", result);
            ConnectionText.Text = "Pro 原生操作完成";
            await SyncContext();
        }
        catch (Exception ex)
        {
            var error = "Pro 操作失败：" + ex.Message;
            if (undoCapture != null)
            {
                try { await SetUndoRecordState(undoCapture.TaskId, "failed"); }
                catch { }
            }
            executionCard.Children.Clear();
            executionCard.Children.Add(new TextBlock { Text = "❌  " + error, TextWrapping = TextWrapping.Wrap, Foreground = Brushes.Firebrick });
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = error });
            await SaveSessionMessage("assistant", error);
            await FinishActionTask( false, error, error: ex.Message);
            AddMessage("小鱼智能", error);
        }
        return true;
    }

    private Task<Layer?> FindActiveLayer(string name) => QueuedTask.Run(() => MapView.Active?.Map.GetLayersAsFlattenedList().FirstOrDefault(layer => string.Equals(layer.Name, name, StringComparison.OrdinalIgnoreCase)));

    private Task<Layout?> FindLayout(string name) => QueuedTask.Run(() => Project.Current?.GetItems<LayoutProjectItem>().FirstOrDefault(item => string.Equals(item.Name, name, StringComparison.OrdinalIgnoreCase))?.GetLayout());

    private async Task<UndoCapture?> PrepareUndoCapture(string taskId, string actionId, string layerName, string layoutName, string elementName)
    {
        if (string.IsNullOrWhiteSpace(taskId) || actionId is not ("layer.set_visibility" or "layer.set_color" or "layer.set_point_size" or "layer.set_polygon_symbol" or "layer.set_outline_color" or "layer.set_line_width" or "layout.set_text" or "layout.set_element_visibility")) return null;
        var projectUri = await QueuedTask.Run(() => Project.Current?.URI ?? "");
        if (string.IsNullOrWhiteSpace(projectUri)) throw new InvalidOperationException("无法读取当前工程位置，未执行修改。");
        var targetKey = actionId.StartsWith("layer.", StringComparison.Ordinal)
            ? layerName
            : JsonSerializer.Serialize(new { layout_name = layoutName, element_name = elementName });
        var description = actionId.StartsWith("layer.", StringComparison.Ordinal) ? $"图层「{layerName}」" : $"布局「{layoutName}」中的「{elementName}」";
        var before = await ReadUndoState(actionId, layerName, layoutName, elementName);
        using var request = Authorized(HttpMethod.Post, "/api/v1/pro-undo");
        request.Content = new StringContent(JsonSerializer.Serialize(new
        {
            action = "prepare", task_id = taskId, action_id = actionId, project_uri = projectUri,
            target_key = targetKey, description,
            before = JsonSerializer.Deserialize<JsonElement>(before)
        }), Encoding.UTF8, "application/json");
        using var response = await Client.SendAsync(request);
        response.EnsureSuccessStatusCode();
        return new UndoCapture(taskId, actionId, projectUri, targetKey, description, before);
    }

    private async Task<string> ReadUndoState(string actionId, string layerName, string layoutName, string elementName)
    {
        object state = await QueuedTask.Run<object>(() =>
        {
            if (actionId.StartsWith("layer.", StringComparison.Ordinal))
            {
                var layer = MapView.Active?.Map.GetLayersAsFlattenedList().FirstOrDefault(item => string.Equals(item.Name, layerName, StringComparison.OrdinalIgnoreCase))
                    ?? throw new InvalidOperationException($"找不到图层「{layerName}」，无法建立撤销点。");
                if (actionId == "layer.set_visibility") return new { kind = "layer_visibility", visible = layer.IsVisible };
                if (layer is not FeatureLayer featureLayer) throw new InvalidOperationException("目标图层不是可恢复符号系统的要素图层。");
                var renderer = featureLayer.GetRenderer(FeatureRendererTarget.Default)
                    ?? throw new InvalidOperationException("无法读取当前符号系统，未执行修改。");
                return new { kind = "layer_renderer", renderer = renderer.ToJson(new ArcGIS.Core.CIM.JsonSerializationSettings { PrettyPrint = false }) };
            }
            var layout = Project.Current?.GetItems<LayoutProjectItem>().FirstOrDefault(item => string.Equals(item.Name, layoutName, StringComparison.OrdinalIgnoreCase))?.GetLayout()
                ?? throw new InvalidOperationException($"找不到布局「{layoutName}」，无法建立撤销点。");
            var element = layout.FindElement(elementName) ?? throw new InvalidOperationException($"找不到布局元素「{elementName}」，无法建立撤销点。");
            if (actionId == "layout.set_element_visibility") return new { kind = "layout_visibility", visible = element.IsVisible };
            if (element is not TextElement textElement) throw new InvalidOperationException("目标布局元素不是文字元素，无法建立撤销点。");
            var text = textElement.TextProperties;
            return new { kind = "layout_text", text = text.Text, font = text.Font, font_size = text.FontSize, font_style = text.FontStyle };
        });
        return JsonSerializer.Serialize(state);
    }

    private async Task<string> ReadUndoState(UndoCapture capture)
    {
        if (capture.ActionId.StartsWith("layer.", StringComparison.Ordinal))
            return await ReadUndoState(capture.ActionId, capture.TargetKey, "", "");
        using var target = JsonDocument.Parse(capture.TargetKey);
        return await ReadUndoState(capture.ActionId, "", target.RootElement.GetProperty("layout_name").GetString() ?? "", target.RootElement.GetProperty("element_name").GetString() ?? "");
    }

    private static bool JsonStateEquals(string left, string right)
    {
        try { return JsonNode.DeepEquals(JsonNode.Parse(left), JsonNode.Parse(right)); }
        catch { return false; }
    }

    private async Task<bool> VerifyUndoRequestedValue(string actionId, string layerName, string layoutName, string elementName, JsonElement arguments, string beforeJson, string afterJson)
    {
        if (actionId == "layer.set_visibility")
            return JsonDocument.Parse(afterJson).RootElement.GetProperty("visible").GetBoolean() == (arguments.TryGetProperty("visible", out var visible) && visible.ValueKind == JsonValueKind.True);
        if (actionId == "layout.set_element_visibility")
            return JsonDocument.Parse(afterJson).RootElement.GetProperty("visible").GetBoolean() == (arguments.TryGetProperty("visible", out var visible) && visible.ValueKind == JsonValueKind.True);
        if (actionId == "layout.set_text")
            return string.Equals(JsonDocument.Parse(afterJson).RootElement.GetProperty("text").GetString(), arguments.TryGetProperty("text", out var text) ? text.ToString() : "", StringComparison.Ordinal);

        var verified = await QueuedTask.Run(() =>
        {
            var featureLayer = MapView.Active?.Map.GetLayersAsFlattenedList().OfType<FeatureLayer>().FirstOrDefault(item => string.Equals(item.Name, layerName, StringComparison.OrdinalIgnoreCase));
            var renderer = featureLayer?.GetRenderer(FeatureRendererTarget.Default);
            if (renderer == null) return false;
            var symbols = renderer switch
            {
                ArcGIS.Core.CIM.CIMSimpleRenderer simple => simple.Symbol?.Symbol is { } symbol ? new[] { symbol } : Array.Empty<ArcGIS.Core.CIM.CIMSymbol>(),
                ArcGIS.Core.CIM.CIMUniqueValueRenderer unique => unique.Groups.SelectMany(group => group.Classes).Where(item => item.Symbol?.Symbol != null).Select(item => item.Symbol!.Symbol).ToArray(),
                ArcGIS.Core.CIM.CIMClassBreaksRenderer breaks => breaks.Breaks.Where(item => item.Symbol?.Symbol != null).Select(item => item.Symbol!.Symbol).ToArray(),
                _ => Array.Empty<ArcGIS.Core.CIM.CIMSymbol>()
            };
            var expectedFillText = arguments.TryGetProperty("fill_color", out var fillValue) ? fillValue.ToString() : "";
            var expectedOutlineText = actionId == "layer.set_outline_color" && arguments.TryGetProperty("color", out var outlineValue) ? outlineValue.ToString() : arguments.TryGetProperty("outline_color", out outlineValue) ? outlineValue.ToString() : "";
            var expectedSimpleText = arguments.TryGetProperty("color", out var simpleColorValue) ? simpleColorValue.ToString() : "";
            ArcGIS.Core.CIM.CIMColor? ParseCimColor(string text) => string.IsNullOrWhiteSpace(text) ? null : System.Windows.Media.ColorConverter.ConvertFromString(text) is System.Windows.Media.Color parsed ? ColorFactory.Instance.CreateColor(parsed) : null;
            var expectedFill = ParseCimColor(expectedFillText);
            var expectedOutline = ParseCimColor(expectedOutlineText);
            var expectedSimple = ParseCimColor(expectedSimpleText);
            var expectedWidth = arguments.TryGetProperty("outline_width", out var widthValue) ? widthValue.ToString() : actionId == "layer.set_line_width" && arguments.TryGetProperty("value", out widthValue) ? widthValue.ToString() : "";
            var fillVisible = arguments.TryGetProperty("fill_visible", out var fillVisibleValue) && fillVisibleValue.ValueKind is JsonValueKind.True or JsonValueKind.False ? fillVisibleValue.GetBoolean() : (bool?)null;
            var polygonSymbols = symbols.OfType<ArcGIS.Core.CIM.CIMPolygonSymbol>().ToArray();
            if (expectedSimple != null)
                return actionId == "layer.set_color" && renderer is ArcGIS.Core.CIM.CIMSimpleRenderer simpleRenderer && simpleRenderer.Symbol?.Symbol?.GetColor() is { } color && ArcGIS.Core.CIM.CIMColor.AreEqual(color, expectedSimple);
            if (expectedFill != null && (polygonSymbols.Length == 0 || polygonSymbols.SelectMany(item => item.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidFill>()).Any(fill => !ArcGIS.Core.CIM.CIMColor.AreEqual(fill.Color, expectedFill)))) return false;
            if (fillVisible.HasValue && (polygonSymbols.Length == 0 || polygonSymbols.SelectMany(item => item.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidFill>()).Any(fill => fill.Enable != fillVisible.Value))) return false;
            if (expectedOutline != null && symbols.OfType<ArcGIS.Core.CIM.CIMPolygonSymbol>().SelectMany(item => item.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidStroke>()).Any(stroke => !ArcGIS.Core.CIM.CIMColor.AreEqual(stroke.Color, expectedOutline))) return false;
            if (!string.IsNullOrWhiteSpace(expectedWidth) && double.TryParse(expectedWidth, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var width) && symbols.OfType<ArcGIS.Core.CIM.CIMLineSymbol>().SelectMany(item => item.SymbolLayers.OfType<ArcGIS.Core.CIM.CIMSolidStroke>()).Any(stroke => Math.Abs(stroke.Width - width) > 0.0001)) return false;
            return expectedFill != null || fillVisible.HasValue || expectedOutline != null || !string.IsNullOrWhiteSpace(expectedWidth);
        });
        if (!verified) return false;
        return !JsonStateEquals(beforeJson, afterJson) || actionId is "layer.set_color" or "layer.set_point_size" or "layer.set_polygon_symbol" or "layer.set_outline_color" or "layer.set_line_width";
    }

    private async Task<bool> CompleteUndoCapture(UndoCapture capture, string afterJson)
    {
        using var request = Authorized(HttpMethod.Post, "/api/v1/pro-undo");
        request.Content = new StringContent(JsonSerializer.Serialize(new { action = "complete", task_id = capture.TaskId, after = JsonDocument.Parse(afterJson).RootElement }), Encoding.UTF8, "application/json");
        using var response = await Client.SendAsync(request);
        return response.IsSuccessStatusCode;
    }

    private async Task RestoreUndoEntry()
    {
        if (!await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/pro-undo");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var record = document.RootElement.GetProperty("records").EnumerateArray().FirstOrDefault();
            if (record.ValueKind == JsonValueKind.Object)
                AddUndoEntryCard(record.GetProperty("task_id").GetString() ?? "", record.GetProperty("description").GetString() ?? "最近一项操作");
        }
        catch { }
    }

    private void AddUndoEntryCard(string taskId, string description, Panel? existingCard = null)
    {
        if (string.IsNullOrWhiteSpace(taskId) || !_shownUndoRecords.Add(taskId)) return;
        var card = new Border { Background = Brushes.White, BorderBrush = new SolidColorBrush(Color.FromRgb(207, 224, 245)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(10), Padding = new Thickness(10), Margin = new Thickness(34, 3, 4, 8) };
        var row = new DockPanel();
        var button = new Button { Content = "↶  撤销上一步", Style = (Style)FindResource("ChipButton"), Padding = new Thickness(10, 5, 10, 5), Margin = new Thickness(8, 0, 0, 0), HorizontalAlignment = HorizontalAlignment.Right };
        DockPanel.SetDock(button, Dock.Right);
        button.Click += async (_, _) =>
        {
            button.IsEnabled = false;
            button.Content = "正在恢复…";
            var (success, message) = await UndoProOperation(taskId);
            button.Content = success ? "✓ 已恢复" : "无法撤销";
            button.Visibility = Visibility.Collapsed;
            var note = new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap, Foreground = success ? new SolidColorBrush(Color.FromRgb(31, 130, 85)) : Brushes.Firebrick, VerticalAlignment = VerticalAlignment.Center };
            row.Children.Insert(0, note);
            ConversationScroll.ScrollToEnd();
        };
        row.Children.Add(button);
        row.Children.Add(new TextBlock { Text = "✓ 结果已核验 · " + description, Foreground = new SolidColorBrush(Color.FromRgb(41, 80, 123)), VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap });
        if (existingCard != null)
        {
            existingCard.Children.Add(new Border { Background = new SolidColorBrush(Color.FromRgb(246, 250, 255)), BorderBrush = new SolidColorBrush(Color.FromRgb(226, 237, 250)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(8), Padding = new Thickness(8, 5, 8, 5), Margin = new Thickness(0, 7, 0, 0), Child = row });
        }
        else
        {
            card.Child = row;
            MessageStack.Children.Add(card);
            ConversationScroll.ScrollToEnd();
        }
    }

    private async Task<(bool Success, string Message)> UndoProOperation(string taskId)
    {
        try
        {
            using var listRequest = Authorized(HttpMethod.Get, "/api/v1/pro-undo");
            using var listResponse = await Client.SendAsync(listRequest);
            listResponse.EnsureSuccessStatusCode();
            using var list = JsonDocument.Parse(await listResponse.Content.ReadAsStringAsync());
            var latest = list.RootElement.GetProperty("records").EnumerateArray().FirstOrDefault();
            if (latest.ValueKind != JsonValueKind.Object || latest.GetProperty("task_id").GetString() != taskId)
                return (false, "此撤销点已不是最近操作，请从最新任务卡撤销。");
            var record = latest;
            var actionId = record.GetProperty("action_id").GetString() ?? "";
            var projectUri = record.GetProperty("project_uri").GetString() ?? "";
            var targetKey = record.GetProperty("target_key").GetString() ?? "";
            var beforeJson = record.GetProperty("before").GetRawText();
            var afterJson = record.GetProperty("after").GetRawText();
            var currentProject = await QueuedTask.Run(() => Project.Current?.URI ?? "");
            if (!string.Equals(projectUri, currentProject, StringComparison.OrdinalIgnoreCase))
            {
                await SetUndoRecordState(taskId, "stale");
                return (false, "当前工程与操作时不同，已保护当前工程，没有执行撤销。");
            }
            var capture = new UndoCapture(taskId, actionId, projectUri, targetKey, record.GetProperty("description").GetString() ?? "", beforeJson);
            var current = await ReadUndoState(capture);
            if (!JsonStateEquals(afterJson, current))
            {
                await SetUndoRecordState(taskId, "stale");
                return (false, "目标状态已被后续修改，已保护当前内容，没有执行撤销。");
            }
            using var before = JsonDocument.Parse(beforeJson);
            var root = before.RootElement;
            if (actionId == "layer.set_visibility")
            {
                var layer = await FindActiveLayer(targetKey) ?? throw new InvalidOperationException("当前地图中找不到原图层。");
                await QueuedTask.Run(() => layer.SetVisibility(root.GetProperty("visible").GetBoolean()));
            }
            else if (actionId.StartsWith("layer.", StringComparison.Ordinal))
            {
                var layer = await FindActiveLayer(targetKey) as FeatureLayer ?? throw new InvalidOperationException("当前地图中找不到原要素图层。");
                var rendererJson = root.GetProperty("renderer").GetString() ?? "";
                await QueuedTask.Run(() =>
                {
                    var restored = ArcGIS.Core.CIM.CIMObject.FromJson(rendererJson, new ArcGIS.Core.CIM.JsonDeserializationSettings()) as ArcGIS.Core.CIM.CIMRenderer
                        ?? throw new InvalidOperationException("无法还原保存的 CIM 符号系统。");
                    layer.SetRenderer(restored, FeatureRendererTarget.Default);
                });
            }
            else
            {
                using var target = JsonDocument.Parse(targetKey);
                var layoutName = target.RootElement.GetProperty("layout_name").GetString() ?? "";
                var elementName = target.RootElement.GetProperty("element_name").GetString() ?? "";
                var layout = await FindLayout(layoutName) ?? throw new InvalidOperationException("当前工程中找不到原布局。");
                await QueuedTask.Run(() =>
                {
                    var element = layout.FindElement(elementName) ?? throw new InvalidOperationException("当前布局中找不到原元素。");
                    if (actionId == "layout.set_element_visibility") element.SetVisible(root.GetProperty("visible").GetBoolean());
                    else if (element is TextElement textElement)
                        textElement.SetTextProperties(new TextProperties(root.GetProperty("text").GetString() ?? "", root.GetProperty("font").GetString() ?? "", root.GetProperty("font_size").GetDouble(), root.GetProperty("font_style").GetString() ?? ""));
                    else throw new InvalidOperationException("原布局对象不再是文字元素。");
                });
            }
            var restoredState = await ReadUndoState(capture);
            if (!JsonStateEquals(beforeJson, restoredState))
            {
                await SetUndoRecordState(taskId, "failed");
                return (false, "恢复操作已执行，但回读结果与快照不符，请检查当前 Pro 工程。");
            }
            await SetUndoRecordState(taskId, "undone");
            await SyncContext(refreshDetails: true);
            return (true, "已从 Pro 重新读取并确认恢复到操作前状态。");
        }
        catch (Exception ex) { return (false, "撤销失败：" + ex.Message); }
    }

    private async Task SetUndoRecordState(string taskId, string state)
    {
        using var request = Authorized(HttpMethod.Post, "/api/v1/pro-undo");
        request.Content = new StringContent(JsonSerializer.Serialize(new { action = state, task_id = taskId }), Encoding.UTF8, "application/json");
        using var response = await Client.SendAsync(request);
        response.EnsureSuccessStatusCode();
    }

    private async Task<bool> TryExecutePlannedOperation(JsonElement plan, string taskId, string? workflowStepLabel = null, string? workflowImpact = null, string? workflowExpected = null, Func<string[], string, Task>? onConfirmed = null, Func<bool?, string, Task>? onCompleted = null)
    {
        var mcpOperationId = plan.TryGetProperty("mcp_operation_id", out var mcpOperationValue) ? mcpOperationValue.GetString() ?? "" : "";
        var toolId = plan.TryGetProperty("tool_id", out var toolValue) ? toolValue.GetString() ?? "" : "";
        if (string.IsNullOrWhiteSpace(toolId) || !toolId.Contains('.')) return false;
        var title = plan.TryGetProperty("summary", out var summaryValue) ? summaryValue.GetString() ?? toolId : toolId;
        if (_featureLayers.Length == 0)
        {
            var hasLayerInput = plan.GetProperty("tool_metadata").GetProperty("parameters").EnumerateArray()
                .Any(parameter => (parameter.GetProperty("direction").GetString() ?? "") == "Input" && (parameter.GetProperty("datatype").GetString() ?? "").Contains("Feature", StringComparison.OrdinalIgnoreCase));
            if (hasLayerInput)
            {
                const string noLayers = "当前地图没有可用的要素图层，请先添加图层后重试。";
                _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = noLayers });
                await SaveSessionMessage("assistant", noLayers);
                if (onCompleted == null) await FinishRemoteTask(taskId, false, noLayers, error: "当前地图没有要素图层", mcpOperationId: mcpOperationId);
                if (onCompleted != null) await onCompleted(false, noLayers);
                AddMessage("小鱼智能", noLayers);
                return true;
            }
        }
        var metadata = plan.GetProperty("tool_metadata");
        var metadataParams = metadata.GetProperty("parameters").EnumerateArray().ToArray();
        var proposed = plan.TryGetProperty("parameters", out var proposedValue) && proposedValue.ValueKind == JsonValueKind.Object ? proposedValue : default;
        var defaultGdb = await QueuedTask.Run(() => Project.Current?.DefaultGeodatabasePath ?? "");
        var panel = new StackPanel { Margin = new Thickness(0, 3, 0, 0) };
        if (!string.IsNullOrWhiteSpace(workflowStepLabel))
        {
            panel.Children.Add(SelectableText(workflowStepLabel, 12, true, new SolidColorBrush(Color.FromRgb(29, 105, 190)), new Thickness(0, 0, 0, 6)));
            panel.Children.Add(SelectableText("影响范围：" + (workflowImpact ?? "未注明"), 10, false, new SolidColorBrush(Color.FromRgb(78, 101, 130)), new Thickness(0, 0, 0, 3)));
            panel.Children.Add(SelectableText("预期产物：" + (workflowExpected ?? "未注明"), 10, false, new SolidColorBrush(Color.FromRgb(78, 101, 130)), new Thickness(0, 0, 0, 6)));
        }
        panel.Children.Add(SelectableText($"地理处理工具：{toolId}", 10, true, new SolidColorBrush(Color.FromRgb(43, 66, 97)), new Thickness(0, 0, 0, 5)));
        if (plan.TryGetProperty("steps", out var steps) && steps.ValueKind == JsonValueKind.Array)
        {
            var stepBox = new Border { Background = new SolidColorBrush(Color.FromRgb(247, 250, 255)), BorderBrush = new SolidColorBrush(Color.FromRgb(229, 237, 248)), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(8), Padding = new Thickness(8), Margin = new Thickness(0, 0, 0, 5) };
            var stepPanel = new StackPanel();
            foreach (var step in steps.EnumerateArray().Take(8))
                stepPanel.Children.Add(SelectableText("• " + (step.GetString() ?? ""), 10, false, new SolidColorBrush(Color.FromRgb(57, 76, 101)), new Thickness(0, 2, 0, 2)));
            stepBox.Child = stepPanel;
            panel.Children.Add(stepBox);
        }
        var editors = new List<(JsonElement Metadata, FrameworkElement Editor)>();
        foreach (var parameter in metadataParams)
        {
            var name = parameter.GetProperty("name").GetString() ?? "";
            var display = parameter.GetProperty("display_name").GetString() ?? name;
            var datatype = parameter.GetProperty("datatype").GetString() ?? "";
            var direction = parameter.GetProperty("direction").GetString() ?? "Input";
            var parameterType = parameter.GetProperty("parameter_type").GetString() ?? "Optional";
            var initial = parameter.GetProperty("value").GetString() ?? "";
            if (proposed.ValueKind == JsonValueKind.Object && proposed.TryGetProperty(name, out var value))
                initial = value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : value.ToString();
            if (direction == "Derived") initial = "";
            var datasetOutput = datatype.Contains("FeatureClass", StringComparison.OrdinalIgnoreCase) || datatype.Contains("RasterDataset", StringComparison.OrdinalIgnoreCase) || datatype.Contains("Table", StringComparison.OrdinalIgnoreCase) || datatype.Contains("Workspace", StringComparison.OrdinalIgnoreCase) || datatype.Contains("File", StringComparison.OrdinalIgnoreCase);
            if (direction == "Output" && datasetOutput && string.IsNullOrWhiteSpace(initial) && !string.IsNullOrWhiteSpace(defaultGdb))
                initial = Path.Combine(defaultGdb, SanitizeFeatureClassName($"XiaoYu_{name}_{DateTime.Now:HHmmss}"));
            var required = parameterType == "Required" && direction != "Derived";
            var label = $"{display} · {datatype}{(required ? "（必填）" : "（可选）")}";
            if (direction == "Derived")
            {
                editors.Add((parameter, new TextBox { Text = "", Visibility = Visibility.Collapsed }));
                continue;
            }
            panel.Children.Add(new TextBlock { Text = label, FontWeight = required ? FontWeights.SemiBold : FontWeights.Normal, Margin = new Thickness(0, 3, 0, 0) });
            FrameworkElement editor;
            var multiValue = parameter.TryGetProperty("multi_value", out var multiValueElement) && multiValueElement.ValueKind == JsonValueKind.True;
            var isLayerParameter = datatype.Contains("Layer", StringComparison.OrdinalIgnoreCase)
                                   || datatype.Contains("Feature", StringComparison.OrdinalIgnoreCase)
                                   || datatype.Contains("TableView", StringComparison.OrdinalIgnoreCase)
                                   || datatype.Contains("RasterDataset", StringComparison.OrdinalIgnoreCase)
                                   || datatype.Contains("Dataset", StringComparison.OrdinalIgnoreCase);
            var isFileParameter = datatype.Contains("File", StringComparison.OrdinalIgnoreCase)
                                  || datatype.Contains("RasterDataset", StringComparison.OrdinalIgnoreCase)
                                  || datatype.Contains("FeatureClass", StringComparison.OrdinalIgnoreCase)
                                  || datatype.Contains("Table", StringComparison.OrdinalIgnoreCase);
            var choices = parameter.GetProperty("choices").EnumerateArray().Select(choice => choice.GetString() ?? "").Where(choice => choice.Length > 0).ToArray();
            if (multiValue)
            {
                editor = new TextBox { Text = initial, AcceptsReturn = false, ToolTip = "多个值请用分号分隔", Margin = new Thickness(0, 2, 0, 6), Padding = new Thickness(6, 4, 6, 4), MinWidth = 360 };
            }
            else if (choices.Length > 0)
            {
                var combo = new ComboBox { IsEditable = true, ItemsSource = choices, Text = initial, Margin = new Thickness(0, 2, 0, 6), Padding = new Thickness(5, 3, 5, 3) };
                editor = combo;
            }
            else if (isLayerParameter && _layers.Length > 0 && direction != "Output")
            {
                var candidates = datatype.Contains("Feature", StringComparison.OrdinalIgnoreCase) && !datatype.Contains("Raster", StringComparison.OrdinalIgnoreCase)
                    ? _featureLayers
                    : _layers;
                var combo = new ComboBox { IsEditable = true, ItemsSource = candidates, Text = initial, Margin = new Thickness(0, 2, 0, 6), Padding = new Thickness(5, 3, 5, 3) };
                editor = combo;
            }
            else
            {
                var textBox = new TextBox { Text = initial, Margin = new Thickness(0, 2, 0, 6), Padding = new Thickness(6, 4, 6, 4), MinWidth = 300 };
                if (isFileParameter)
                {
                    var row = new Grid { Margin = new Thickness(0, 2, 0, 6) };
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                    textBox.Margin = new Thickness(0, 0, 5, 0);
                    row.Children.Add(textBox);
                    var browse = new Button { Content = direction == "Output" ? "选择输出…" : "浏览…", Padding = new Thickness(8, 3, 8, 3), VerticalAlignment = VerticalAlignment.Stretch };
                    browse.Click += (_, _) =>
                    {
                        if (direction == "Output")
                        {
                            var save = new SaveFileDialog { Title = $"选择 {display} 输出位置", FileName = Path.GetFileName(textBox.Text), InitialDirectory = Directory.Exists(Path.GetDirectoryName(textBox.Text)) ? Path.GetDirectoryName(textBox.Text) : null, OverwritePrompt = true };
                            if (save.ShowDialog() == true) textBox.Text = save.FileName;
                        }
                        else
                        {
                            var open = new OpenFileDialog { Title = $"选择 {display}", CheckFileExists = true, FileName = textBox.Text };
                            if (open.ShowDialog() == true) textBox.Text = open.FileName;
                        }
                    };
                    Grid.SetColumn(browse, 1);
                    row.Children.Add(browse);
                    editor = textBox;
                    panel.Children.Add(row);
                    editors.Add((parameter, editor));
                    continue;
                }
                editor = textBox;
            }
            editors.Add((parameter, editor));
            panel.Children.Add(editor);
        }
        string? ValidateParameters()
        {
            var missing = editors.Where(entry => entry.Metadata.GetProperty("direction").GetString() != "Derived"
                                                  && entry.Metadata.GetProperty("parameter_type").GetString() == "Required"
                                                  && string.IsNullOrWhiteSpace((entry.Editor is ComboBox combo ? combo.Text : entry.Editor is TextBox box ? box.Text : "").Trim()))
                .Select(entry => entry.Metadata.GetProperty("display_name").GetString() ?? entry.Metadata.GetProperty("name").GetString() ?? "参数")
                .ToArray();
            return missing.Length == 0 ? null : "请先填写必填参数：" + string.Join("、", missing);
        }
        var confirmation = CreateInlineConfirmation($"地理处理计划 · {title}", "确认后会调用当前 ArcGIS Pro 的地理处理工具，并按下方参数执行。", title, panel, ValidateParameters);
        MessageStack.Children.Add(confirmation.Card);
        ConversationScroll.ScrollToEnd();
        if (!await WaitForMcpConfirmation(confirmation, mcpOperationId))
        {
            var expired = _activeMcpCancelState == "expired";
            var canceled = expired ? "确认等待已过期，地理处理工具没有执行。" : "已取消执行，工程数据未修改。";
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = "assistant", ["content"] = canceled });
            await SaveSessionMessage("assistant", canceled);
            if (onCompleted == null) await FinishRemoteTask(taskId, false, canceled, error: expired ? "确认等待超时" : "用户取消", mcpOperationId: mcpOperationId, stateOverride: expired ? "已过期" : "已取消");
            if (onCompleted != null) await onCompleted(null, canceled);
            AddMessage("小鱼智能", canceled);
            return true;
        }
        if (!await UpdateMcpOperationState(mcpOperationId, "running", "用户已确认，ArcGIS Pro 正在执行地理处理工具。"))
        {
            AddMessage("小鱼智能", "该地理处理操作已取消、过期或状态已变化，没有执行修改。");
            if (onCompleted != null) await onCompleted(false, "操作状态已变化，未执行当前步骤。");
            return true;
        }
        var argumentValues = new List<string>();
        var missing = new List<string>();
        var outputValues = new List<string>();
        foreach (var entry in editors)
        {
            var parameter = entry.Metadata;
            var name = parameter.GetProperty("name").GetString() ?? "";
            var direction = parameter.GetProperty("direction").GetString() ?? "Input";
            var parameterType = parameter.GetProperty("parameter_type").GetString() ?? "Optional";
            var value = entry.Editor is ComboBox combo ? combo.Text : entry.Editor is TextBox box ? box.Text : "";
            value = value.Trim();
            if (parameterType == "Required" && direction != "Derived" && string.IsNullOrWhiteSpace(value))
                missing.Add(parameter.GetProperty("display_name").GetString() ?? name);
            if (direction == "Output" && !string.IsNullOrWhiteSpace(value)) outputValues.Add(value);
            argumentValues.Add(value);
        }
        if (missing.Count > 0)
        {
            var error = "以下必填参数尚未填写：" + string.Join("、", missing);
            MessageBox.Show(error, "参数不完整");
            if (onCompleted == null) await FinishRemoteTask(taskId, false, error, error: error, mcpOperationId: mcpOperationId);
            else await onCompleted(false, error);
            return true;
        }
        var outputPath = outputValues.FirstOrDefault() ?? "";
        var inputSummary = string.Join("；", metadataParams.Select((parameter, index) => $"{parameter.GetProperty("display_name").GetString()}={argumentValues[index]}").Where(value => !value.EndsWith("=")));
        if (onConfirmed != null) await onConfirmed(argumentValues.ToArray(), outputPath);
        var succeeded = await RunGeoprocessing(toolId, Geoprocessing.MakeValueArray(argumentValues.Cast<object>().ToArray()), outputPath, title, inputSummary, taskId, mcpOperationId, finalizeTask: onCompleted == null);
        if (onCompleted != null) await onCompleted(succeeded, succeeded ? $"完成：{outputPath}" : "地理处理步骤未成功完成");
        return true;
    }

    private async Task<bool> TryExecutePlannedWorkflow(JsonElement plan, string taskId, int startStep = 0, List<JsonElement>? priorResults = null, string operationId = "")
    {
        if (!plan.TryGetProperty("workflow_steps", out var stepArray) || stepArray.ValueKind != JsonValueKind.Array) return false;
        var steps = stepArray.EnumerateArray().Select(item => item.Clone()).ToArray();
        if (steps.Length is < 2 or > 12 || startStep < 0 || startStep >= steps.Length) return false;
        var results = priorResults ?? new List<JsonElement>();
        var allResultLayers = results.SelectMany(item => item.TryGetProperty("result_layers", out var layers) && layers.ValueKind == JsonValueKind.Array
                ? layers.EnumerateArray().Select(layer => layer.GetString() ?? "") : Array.Empty<string>())
            .Where(name => !string.IsNullOrWhiteSpace(name)).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        var lastOutput = results.LastOrDefault(item => item.TryGetProperty("state", out var state) && state.GetString() == "成功" && item.TryGetProperty("output_path", out var path) && !string.IsNullOrWhiteSpace(path.GetString()));
        var priorOutput = lastOutput.ValueKind == JsonValueKind.Object && lastOutput.TryGetProperty("output_path", out var previousPath) ? previousPath.GetString() ?? "" : "";
        object BuildStoredPlan() => new
        {
            summary = plan.TryGetProperty("summary", out var summary) ? summary.GetString() ?? "GIS 分阶段工作流" : "GIS 分阶段工作流",
            steps = steps.Select(step => new
            {
                tool_id = step.GetProperty("tool_id").GetString(),
                summary = step.GetProperty("summary").GetString(),
                parameters = step.GetProperty("parameters").EnumerateObject().ToDictionary(p => p.Name, p => p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() ?? "" : p.Value.ToString()),
                impact = step.GetProperty("impact").GetString(),
                expected_output = step.GetProperty("expected_output").GetString(),
                tool_metadata = step.GetProperty("tool_metadata").Clone()
            }).ToArray()
        };
        var storedPlan = BuildStoredPlan();
        await UpdateRemoteTaskProgress(taskId, null, $"工作流已准备 · 共 {steps.Length} 步", workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: startStep, stepResults: results);
        for (var index = startStep; index < steps.Length; index++)
        {
            var source = steps[index];
            var parameters = source.GetProperty("parameters").EnumerateObject().ToDictionary(p => p.Name, p => p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() ?? "" : p.Value.ToString());
            foreach (var key in parameters.Keys.ToArray())
                if (parameters[key].Contains("${上一步输出}", StringComparison.Ordinal))
                {
                    if (string.IsNullOrWhiteSpace(priorOutput))
                    {
                        var missing = $"工作流第 {index + 1} 步需要上一步输出，但前序步骤没有生成可用路径。";
                        await FinishRemoteTask(taskId, false, missing, error: missing, mcpOperationId: operationId, resultLayers: allResultLayers.ToArray(), workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: index, stepResults: results);
                        return true;
                    }
                    parameters[key] = parameters[key].Replace("${上一步输出}", priorOutput, StringComparison.Ordinal);
                }
            var executable = JsonSerializer.SerializeToElement(new
            {
                tool_id = source.GetProperty("tool_id").GetString(),
                summary = source.GetProperty("summary").GetString(),
                parameters,
                tool_metadata = source.GetProperty("tool_metadata").Clone()
            });
            var stepLabel = $"工作流第 {index + 1}/{steps.Length} 步 · {source.GetProperty("summary").GetString()}";
            bool? stepSucceeded = null;
            var stepMessage = "等待确认";
            var outputPath = "";
            await UpdateRemoteTaskProgress(taskId, (int)(index * 100.0 / steps.Length), stepLabel, workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: index, stepResults: results);
            await TryExecutePlannedOperation(
                executable, taskId, stepLabel,
                source.GetProperty("impact").GetString(), source.GetProperty("expected_output").GetString(),
                async (values, output) =>
                {
                    outputPath = output;
                    if (index == startStep && !string.IsNullOrWhiteSpace(operationId))
                        await UpdateMcpOperationState(operationId, "running", $"已确认工作流第 {index + 1} 步，开始执行。后续步骤仍会逐步确认。");
                    var metadata = source.GetProperty("tool_metadata").GetProperty("parameters").EnumerateArray().ToArray();
                    foreach (var pair in metadata.Select((item, parameterIndex) => (item, parameterIndex)))
                    {
                        var name = pair.item.GetProperty("name").GetString() ?? "";
                        if (!string.IsNullOrWhiteSpace(name) && pair.parameterIndex < values.Length) parameters[name] = values[pair.parameterIndex];
                    }
                    var mutableSteps = steps.Select((item, stepIndex) => stepIndex == index
                        ? new { tool_id = item.GetProperty("tool_id").GetString(), summary = item.GetProperty("summary").GetString(), parameters = stepIndex == index ? parameters : new Dictionary<string, string>(), impact = item.GetProperty("impact").GetString(), expected_output = item.GetProperty("expected_output").GetString(), tool_metadata = item.GetProperty("tool_metadata").Clone() }
                        : new { tool_id = item.GetProperty("tool_id").GetString(), summary = item.GetProperty("summary").GetString(), parameters = item.GetProperty("parameters").EnumerateObject().ToDictionary(p => p.Name, p => p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() ?? "" : p.Value.ToString()), impact = item.GetProperty("impact").GetString(), expected_output = item.GetProperty("expected_output").GetString(), tool_metadata = item.GetProperty("tool_metadata").Clone() }).ToArray();
                    storedPlan = new { summary = plan.TryGetProperty("summary", out var workflowSummary) ? workflowSummary.GetString() ?? "GIS 分阶段工作流" : "GIS 分阶段工作流", steps = mutableSteps };
                    await UpdateRemoteTaskProgress(taskId, null, $"第 {index + 1} 步已确认，正在执行", output, workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: index, stepResults: results);
                },
                async (success, message) => { stepSucceeded = success; stepMessage = message; });
            if (stepSucceeded == null)
            {
                var canceled = _activeMcpCancelState == "expired" ? "已过期" : "已取消";
                var message = stepMessage == "等待确认" ? "用户取消了工作流步骤，尚未执行该步骤。" : stepMessage;
                await FinishRemoteTask(taskId, false, message, error: canceled == "已取消" ? "用户取消" : "确认等待超时", mcpOperationId: operationId, stateOverride: canceled, resultLayers: allResultLayers.ToArray(), workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: index, stepResults: results);
                return true;
            }
            var resultItem = JsonSerializer.SerializeToElement(new { index, state = stepSucceeded.Value ? "成功" : "失败", summary = source.GetProperty("summary").GetString(), tool_id = source.GetProperty("tool_id").GetString(), parameters, output_path = outputPath, result_layers = Array.Empty<string>(), result = stepMessage });
            results.Add(resultItem);
            if (!stepSucceeded.Value)
            {
                await FinishRemoteTask(taskId, false, $"工作流在第 {index + 1} 步失败，可从此步骤继续。\n{stepMessage}", outputPath, stepMessage, operationId, resultLayers: allResultLayers.ToArray(), workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: index, stepResults: results);
                return true;
            }
            var outputLayer = string.IsNullOrWhiteSpace(outputPath) ? null : await FindActiveLayer(Path.GetFileNameWithoutExtension(outputPath));
            var stepLayers = outputLayer == null ? Array.Empty<string>() : new[] { outputLayer.Name };
            allResultLayers.AddRange(stepLayers.Where(name => !allResultLayers.Contains(name, StringComparer.OrdinalIgnoreCase)));
            results[^1] = JsonSerializer.SerializeToElement(new { index, state = "成功", summary = source.GetProperty("summary").GetString(), tool_id = source.GetProperty("tool_id").GetString(), parameters, output_path = outputPath, result_layers = stepLayers, result = stepMessage });
            priorOutput = outputPath;
            await UpdateRemoteTaskProgress(taskId, (int)((index + 1) * 100.0 / steps.Length), $"已完成第 {index + 1}/{steps.Length} 步", outputPath, workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: Math.Min(index + 1, steps.Length - 1), stepResults: results);
        }
        var summaryText = $"分阶段工作流已完成，共执行 {steps.Length} 步。";
        var finalPath = results.LastOrDefault(item => item.TryGetProperty("output_path", out var path) && !string.IsNullOrWhiteSpace(path.GetString()));
        var finalOutput = finalPath.ValueKind == JsonValueKind.Object && finalPath.TryGetProperty("output_path", out var finalPathValue) ? finalPathValue.GetString() ?? "" : "";
        await FinishRemoteTask(taskId, true, summaryText, finalOutput, mcpOperationId: operationId, resultLayers: allResultLayers.ToArray(), workflowPlan: JsonSerializer.SerializeToElement(storedPlan), currentStep: steps.Length, stepResults: results);
        AddMessage("小鱼智能", summaryText);
        return true;
    }

    private static string SanitizeFeatureClassName(string value)
    {
        var cleaned = System.Text.RegularExpressions.Regex.Replace(value.Trim(), @"[^\p{L}\p{N}_]", "_");
        if (cleaned.Length == 0) cleaned = "XiaoYu_Output";
        if (char.IsDigit(cleaned[0])) cleaned = "_" + cleaned;
        return cleaned.Length > 50 ? cleaned[..50] : cleaned;
    }

    private void PromptBox_KeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key != Key.Enter || (Keyboard.Modifiers & ModifierKeys.Shift) != 0) return;
        e.Handled = true;
        _ = SendPrompt();
    }

    private void Quick_Click(object sender, RoutedEventArgs e)
    {
        if (sender is Button button && button.Tag is string text) PromptBox.Text = text;
        PromptBox.Focus();
        PromptBox.CaretIndex = PromptBox.Text.Length;
    }

    private void Suggestion_Click(object sender, RoutedEventArgs e)
    {
        if (sender is Button button) PromptBox.Text = button.Content?.ToString() ?? "";
        PromptBox.Focus();
    }

    private void More_Click(object sender, RoutedEventArgs e)
    {
        var menu = new ContextMenu();
        var catalog = new MenuItem { Header = "ArcGIS Pro 地理处理工具目录…" };
        catalog.Click += async (_, _) => await ShowGeoprocessingCatalog();
        menu.Items.Add(catalog);
        menu.Items.Add(new Separator());
        AddMenu(menu, "坐标系检查", "检查当前工程图层坐标系，列出不一致或未知的图层。");
        AddMenu(menu, "要素统计", "统计当前工程每个图层的要素数量和数据类型。");
        AddMenu(menu, "数据质量检查", "检查当前工程图层的无效几何和缺失坐标系。");
        AddMenu(menu, "生成 ArcPy 脚本", "根据当前工程图层生成可审阅的 ArcPy 脚本，只生成代码，不要执行。");
        var history = new MenuItem { Header = "任务历史" };
        history.Click += async (_, _) => await ShowTaskHistory();
        menu.Items.Add(history);
        var workflows = new MenuItem { Header = "桌面端共享工作流…" };
        workflows.Click += async (_, _) => await InsertSharedWorkflow();
        menu.Items.Add(workflows);
        var run = new MenuItem { Header = "运行 ArcPy 脚本…" };
        run.Click += (_, _) => RunArcPyScript();
        menu.Items.Add(run);
        menu.IsOpen = true;
    }

    private async Task ShowGeoprocessingCatalog()
    {
        if (!await EnsureBridge())
        {
            AddMessage("小鱼智能", "请先启动桌面端并连接 ArcGIS Pro，再浏览当前 Pro 环境的地理处理工具目录。");
            return;
        }

        var query = new TextBox { MinWidth = 300, Height = 32, VerticalContentAlignment = VerticalAlignment.Center, ToolTip = "可搜索工具英文名、别名或关键词" };
        var toolbox = new ComboBox { MinWidth = 150, Height = 32, Margin = new Thickness(7, 0, 0, 0) };
        toolbox.Items.Add(new ComboBoxItem { Content = "所有工具箱", Tag = "" });
        toolbox.SelectedIndex = 0;
        var search = new Button { Content = "搜索", Padding = new Thickness(12, 5, 12, 5), Margin = new Thickness(7, 0, 0, 0) };
        var previous = new Button { Content = "上一页", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 6, 0), IsEnabled = false };
        var next = new Button { Content = "下一页", Padding = new Thickness(10, 4, 10, 4), IsEnabled = false };
        var pageText = new TextBlock { Text = "", VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(9, 0, 0, 0), Foreground = new SolidColorBrush(Color.FromRgb(100, 119, 145)) };
        var status = new TextBlock { Text = "正在读取 ArcGIS Pro 工具目录…", Margin = new Thickness(10, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center, Foreground = new SolidColorBrush(Color.FromRgb(100, 119, 145)) };
        var results = new ListBox { MinWidth = 330, BorderThickness = new Thickness(1), BorderBrush = new SolidColorBrush(Color.FromRgb(218, 230, 247)), Background = Brushes.White };
        var details = new TextBox { IsReadOnly = true, TextWrapping = TextWrapping.Wrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto, BorderThickness = new Thickness(1), BorderBrush = new SolidColorBrush(Color.FromRgb(218, 230, 247)), Background = new SolidColorBrush(Color.FromRgb(249, 251, 255)), Padding = new Thickness(11), Text = "选择工具查看 ArcPy 参数定义。" };
        var run = new Button { Content = "使用此工具…", Padding = new Thickness(14, 7, 14, 7), IsEnabled = false, HorizontalAlignment = HorizontalAlignment.Right };
        var page = 1;
        var total = 0;
        var pageSize = 60;
        var detailRequestId = 0;
        JsonElement? selectedMetadata = null;

        var header = new StackPanel();
        var filters = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(12, 12, 12, 8) };
        filters.Children.Add(query); filters.Children.Add(toolbox); filters.Children.Add(search);
        header.Children.Add(filters);
        var content = new Grid { Margin = new Thickness(12, 0, 12, 8) };
        content.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(0.44, GridUnitType.Star) });
        content.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(0.56, GridUnitType.Star) });
        Grid.SetColumn(results, 0); Grid.SetColumn(details, 1);
        results.Margin = new Thickness(0, 0, 8, 0);
        content.Children.Add(results); content.Children.Add(details);
        var footer = new Grid { Margin = new Thickness(12, 0, 12, 12) };
        footer.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        footer.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        var pageControls = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
        pageControls.Children.Add(previous); pageControls.Children.Add(next); pageControls.Children.Add(pageText); pageControls.Children.Add(status);
        Grid.SetColumn(pageControls, 0); Grid.SetColumn(run, 1);
        footer.Children.Add(pageControls); footer.Children.Add(run);
        var panel = new DockPanel();
        DockPanel.SetDock(header, Dock.Top); DockPanel.SetDock(footer, Dock.Bottom);
        panel.Children.Add(header); panel.Children.Add(footer); panel.Children.Add(content);
        var window = new Window
        {
            Title = "ArcGIS Pro 地理处理工具目录",
            Content = panel,
            Width = 900,
            Height = 620,
            MinWidth = 700,
            MinHeight = 480,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = Application.Current.MainWindow,
            Background = Brushes.White
        };

        async Task LoadTools()
        {
            selectedMetadata = null;
            run.IsEnabled = false;
            results.Items.Clear();
            details.Text = "选择工具查看 ArcPy 参数定义。";
            status.Text = "正在搜索…";
            var toolboxValue = toolbox.SelectedItem is ComboBoxItem category ? category.Tag?.ToString() ?? "" : "";
            var url = $"/api/v1/geoprocessing/tools?q={Uri.EscapeDataString(query.Text.Trim())}&toolbox={Uri.EscapeDataString(toolboxValue)}&page={page}&page_size={pageSize}";
            try
            {
                using var request = Authorized(HttpMethod.Get, url);
                using var response = await Client.SendAsync(request);
                var body = await response.Content.ReadAsStringAsync();
                using var data = JsonDocument.Parse(body);
                if (!response.IsSuccessStatusCode)
                    throw new InvalidOperationException(data.RootElement.TryGetProperty("message", out var message) ? message.GetString() : $"HTTP {(int)response.StatusCode}");
                total = data.RootElement.GetProperty("total").GetInt32();
                foreach (var categoryName in data.RootElement.GetProperty("categories").EnumerateArray().Select(item => item.GetString() ?? "").Where(value => value.Length > 0))
                {
                    if (toolbox.Items.OfType<ComboBoxItem>().Any(item => string.Equals(item.Tag?.ToString(), categoryName, StringComparison.OrdinalIgnoreCase))) continue;
                    toolbox.Items.Add(new ComboBoxItem { Content = categoryName, Tag = categoryName });
                }
                foreach (var item in data.RootElement.GetProperty("tools").EnumerateArray())
                {
                    var entry = new ToolCatalogEntry(item.GetProperty("name").GetString() ?? "", item.GetProperty("tool_id").GetString() ?? "", item.GetProperty("toolbox").GetString() ?? "");
                    results.Items.Add(new ListBoxItem { Content = $"{entry.ToolId}   ·   {entry.Name}", Tag = entry, ToolTip = $"工具箱分类：{entry.Toolbox}" });
                }
                var pages = Math.Max(1, (int)Math.Ceiling(total / (double)pageSize));
                pageText.Text = $"第 {page}/{pages} 页 · 共 {total:N0} 个工具";
                previous.IsEnabled = page > 1;
                next.IsEnabled = page < pages;
                status.Text = results.Items.Count == 0 ? "没有匹配的工具" : "双击工具或选择后查看参数";
            }
            catch (Exception ex)
            {
                status.Text = "读取失败：" + ex.Message;
                details.Text = "请确认桌面端已配置并检测 ArcGIS Pro Python 环境。\n\n" + ex.Message;
            }
        }

        search.Click += async (_, _) => { page = 1; await LoadTools(); };
        query.KeyDown += async (_, e) => { if (e.Key == Key.Enter) { e.Handled = true; page = 1; await LoadTools(); } };
        toolbox.SelectionChanged += async (_, _) => { if (window.IsVisible) { page = 1; await LoadTools(); } };
        previous.Click += async (_, _) => { if (page > 1) { page--; await LoadTools(); } };
        next.Click += async (_, _) => { page++; await LoadTools(); };
        results.SelectionChanged += async (_, _) =>
        {
            if (results.SelectedItem is not ListBoxItem selected || selected.Tag is not ToolCatalogEntry entry) return;
            var requestId = ++detailRequestId;
            selectedMetadata = null; run.IsEnabled = false; status.Text = "正在读取工具参数…";
            try
            {
                using var request = Authorized(HttpMethod.Get, "/api/v1/geoprocessing/tools/" + Uri.EscapeDataString(entry.Name));
                using var response = await Client.SendAsync(request);
                var body = await response.Content.ReadAsStringAsync();
                using var data = JsonDocument.Parse(body);
                if (!response.IsSuccessStatusCode)
                    throw new InvalidOperationException(data.RootElement.TryGetProperty("message", out var message) ? message.GetString() : $"HTTP {(int)response.StatusCode}");
                if (requestId != detailRequestId || !window.IsVisible) return;
                var root = data.RootElement;
                if (root.TryGetProperty("error", out var error)) throw new InvalidOperationException(error.GetString());
                selectedMetadata = root.Clone();
                var usage = root.TryGetProperty("usage", out var usageValue) ? usageValue.GetString() ?? "" : "";
                var parameters = root.GetProperty("parameters").EnumerateArray().Select(parameter =>
                {
                    var name = parameter.GetProperty("display_name").GetString() ?? parameter.GetProperty("name").GetString() ?? "参数";
                    var type = parameter.GetProperty("datatype").GetString() ?? "未知类型";
                    var direction = parameter.GetProperty("direction").GetString() ?? "Input";
                    var requirement = parameter.GetProperty("parameter_type").GetString() ?? "Optional";
                    var multi = parameter.TryGetProperty("multi_value", out var multiValue) && multiValue.GetBoolean() ? " · 多值" : "";
                    return $"• {name} · {type} · {direction} · {(requirement == "Required" ? "必填" : "可选")}{multi}";
                });
                details.Text = $"工具：{entry.ToolId}\nArcPy 名称：{entry.Name}\n工具箱分类：{entry.Toolbox}\n\n说明：\n{usage}\n\n参数：\n{string.Join("\n", parameters)}";
                run.IsEnabled = true;
                status.Text = "参数已读取；运行前仍会显示可编辑的确认表单";
            }
            catch (Exception ex)
            {
                if (requestId == detailRequestId)
                {
                    details.Text = "无法读取工具参数：" + ex.Message;
                    status.Text = "工具参数读取失败";
                }
            }
        };
        results.MouseDoubleClick += (_, _) => { if (run.IsEnabled) run.RaiseEvent(new RoutedEventArgs(Button.ClickEvent)); };
        run.Click += async (_, _) =>
        {
            if (results.SelectedItem is not ListBoxItem selected || selected.Tag is not ToolCatalogEntry entry || selectedMetadata is not JsonElement metadata) return;
            var input = $"选择 Pro 地理处理工具：{entry.ToolId}";
            var taskId = await StartRemoteTask($"ArcGIS Pro · {entry.ToolId}", input);
            var planJson = JsonSerializer.Serialize(new
            {
                tool_id = entry.ToolId,
                summary = $"运行 ArcGIS Pro 工具「{entry.ToolId}」",
                steps = new[] { "读取当前 Pro 工具参数定义", "检查并确认每个工具参数", "调用 ArcGIS Pro 地理处理执行器" },
                parameters = new Dictionary<string, string>(),
                tool_metadata = metadata
            });
            using var plan = JsonDocument.Parse(planJson);
            window.Close();
            await TryExecutePlannedOperation(plan.RootElement, taskId);
        };

        await LoadTools();
        window.ShowDialog();
    }

    private async Task InsertSharedWorkflow()
    {
        if (!await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/workflows");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var workflows = data.RootElement.GetProperty("workflows").EnumerateArray().ToArray();
            if (workflows.Length == 0) { MessageBox.Show("桌面端还没有可用的共享工作流。", "工作流"); return; }
            var menu = new ContextMenu { MaxHeight = 260 };
            foreach (var workflow in workflows)
            {
                var name = workflow.GetProperty("name").GetString() ?? "GIS 工作流";
                var description = workflow.GetProperty("description").GetString() ?? "";
                var definition = workflow.GetProperty("definition").GetString() ?? "";
                var item = new MenuItem { Header = "▦  " + name, ToolTip = description };
                item.Click += (_, _) =>
                {
                    PromptBox.Text = $"请参考并执行桌面端共享工作流【{name}】。\n工作流说明：{description}\n工作流步骤：\n{definition}\n\n我的任务：\n" + PromptBox.Text;
                    PromptBox.Focus(); PromptBox.CaretIndex = PromptBox.Text.Length;
                };
                menu.Items.Add(item);
            }
            menu.PlacementTarget = SkillsButton; menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom; menu.IsOpen = true;
        }
        catch (Exception ex) { MessageBox.Show("读取共享工作流失败：" + ex.Message, "工作流"); }
    }

    private void AddMenu(ContextMenu menu, string label, string prompt)
    {
        var item = new MenuItem { Header = label };
        item.Click += (_, _) => { PromptBox.Text = prompt; PromptBox.Focus(); };
        menu.Items.Add(item);
    }

    private void Attach_Click(object sender, RoutedEventArgs e)
    {
        var menu = new ContextMenu();
        var attachment = new MenuItem { Header = "📎  添加数据或附件…" };
        attachment.Click += (_, _) =>
        {
            var dialog = new OpenFileDialog { Title = "选择 GIS 数据、文档或图片", Filter = "支持的附件|*.shp;*.gpkg;*.geojson;*.json;*.tif;*.tiff;*.csv;*.pdf;*.txt;*.md;*.py;*.png;*.jpg;*.jpeg;*.bmp|所有文件|*.*", Multiselect = true };
            if (dialog.ShowDialog() == true) AddFileAttachments(dialog.FileNames);
        };
        var layers = new MenuItem { Header = "▱  选择当前图层…" };
        layers.Click += (_, _) => Layers_Click(sender, e);
        var extent = new MenuItem { Header = "◎  引用当前地图范围" };
        extent.Click += (_, _) => PromptBox.Text += $"\n地图范围：{_extent}；坐标系：{_spatialReference}";
        var knowledge = new MenuItem { Header = "⌕  检索本地知识库", IsCheckable = true, IsChecked = _useKnowledge };
        knowledge.Click += (_, _) => { _useKnowledge = knowledge.IsChecked; InputContextText.Text = $"{_layers.Length} 个图层 · 知识检索{(_useKnowledge ? "开启" : "关闭")}"; };
        menu.Items.Add(attachment); menu.Items.Add(layers); menu.Items.Add(extent); menu.Items.Add(knowledge);
        menu.PlacementTarget = AttachButton; menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Top; menu.IsOpen = true;
    }

    private void Layers_Click(object sender, RoutedEventArgs e)
    {
        var menu = new ContextMenu { MaxHeight = 240 };
        if (_layers.Length == 0)
            menu.Items.Add(new MenuItem { Header = "当前地图还没有图层", IsEnabled = false });
        else
            foreach (var layer in _layers)
            {
                var item = new MenuItem { Header = "▱  " + layer, ToolTip = "点击将图层加入当前任务" };
                item.Click += (_, _) =>
                {
                    AddLayerAttachment(layer);
                };
                menu.Items.Add(item);
            }
        menu.PlacementTarget = LayersButton; menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Top; menu.IsOpen = true;
    }

    private void Prompt_DragOver(object sender, DragEventArgs e)
    {
        e.Effects = e.Data.GetFormats().Length > 0 ? DragDropEffects.Copy : DragDropEffects.None;
        e.Handled = true;
    }

    private void Prompt_Drop(object sender, DragEventArgs e)
    {
        try
        {
            if (e.Data.GetData(DataFormats.FileDrop) is string[] paths)
            {
                var files = new List<string>();
                foreach (var path in paths)
                {
                    if (File.Exists(path)) files.Add(path);
                    else if (Directory.Exists(path)) files.AddRange(Directory.EnumerateFiles(path, "*", SearchOption.AllDirectories).Where(IsSupportedAttachment));
                }
                AddFileAttachments(files);
                return;
            }
            var text = e.Data.GetData(DataFormats.UnicodeText) as string ?? e.Data.GetData(DataFormats.Text) as string;
            if (string.IsNullOrWhiteSpace(text))
                foreach (var format in e.Data.GetFormats())
                {
                    try
                    {
                        var value = e.Data.GetData(format)?.ToString();
                        if (!string.IsNullOrWhiteSpace(value) && _layers.Any(layer => value.Contains(layer, StringComparison.OrdinalIgnoreCase))) { text = value; break; }
                    }
                    catch { }
                }
            if (string.IsNullOrWhiteSpace(text)) return;
            var matchingLayer = _layers.FirstOrDefault(layer => string.Equals(layer, text.Trim(), StringComparison.OrdinalIgnoreCase) || text.Contains(layer, StringComparison.OrdinalIgnoreCase));
            if (matchingLayer != null) AddLayerAttachment(matchingLayer);
            else if (File.Exists(text.Trim())) AddFileAttachments(new[] { text.Trim() });
        }
        catch (Exception ex) { ConnectionText.Text = "添加拖入附件失败：" + ex.Message; }
    }

    private void LayerList_MouseDown(object sender, MouseButtonEventArgs e) => _layerDragStart = e.GetPosition(LayersList);

    private void LayerList_MouseMove(object sender, MouseEventArgs e)
    {
        if (e.LeftButton != MouseButtonState.Pressed || LayersList.SelectedItem is not string detail) return;
        var current = e.GetPosition(LayersList);
        if (Math.Abs(current.X - _layerDragStart.X) < SystemParameters.MinimumHorizontalDragDistance
            && Math.Abs(current.Y - _layerDragStart.Y) < SystemParameters.MinimumVerticalDragDistance) return;
        var name = detail.Split(" ·", 2, StringSplitOptions.None)[0];
        if (!string.IsNullOrWhiteSpace(name)) DragDrop.DoDragDrop(LayersList, name, DragDropEffects.Copy);
    }

    private static bool IsSupportedAttachment(string path)
    {
        var extension = Path.GetExtension(path).ToLowerInvariant();
        return extension is ".shp" or ".gpkg" or ".geojson" or ".json" or ".tif" or ".tiff" or ".csv" or ".pdf" or ".txt" or ".md" or ".py" or ".png" or ".jpg" or ".jpeg" or ".bmp";
    }

    private void AddFileAttachments(IEnumerable<string> paths)
    {
        foreach (var path in paths.Where(File.Exists).Where(IsSupportedAttachment).Distinct(StringComparer.OrdinalIgnoreCase))
        {
            if (_attachments.Any(item => string.Equals(item.Path, path, StringComparison.OrdinalIgnoreCase))) continue;
            var extension = Path.GetExtension(path).ToLowerInvariant();
            var kind = extension is ".png" or ".jpg" or ".jpeg" or ".bmp" ? "image" : extension is ".shp" or ".gpkg" or ".geojson" or ".tif" or ".tiff" ? "gis" : "file";
            _attachments.Add(new ChatAttachment(Path.GetFileName(path), path, kind));
        }
        RenderAttachments();
    }

    private void AddLayerAttachment(string layer)
    {
        if (_attachments.Any(item => item.Kind == "layer" && string.Equals(item.Name, layer, StringComparison.OrdinalIgnoreCase))) return;
        var detail = _layerDetails.FirstOrDefault(item => item.StartsWith(layer + " ·", StringComparison.OrdinalIgnoreCase)) ?? layer;
        _attachments.Add(new ChatAttachment(layer, "", "layer", detail));
        RenderAttachments();
    }

    private void RenderAttachments()
    {
        AttachmentItemsPanel.Children.Clear();
        AttachmentTray.Visibility = _attachments.Count == 0 ? Visibility.Collapsed : Visibility.Visible;
        foreach (var attachment in _attachments.ToArray())
        {
            var chip = new Button
            {
                Content = $"{(attachment.Kind == "layer" ? "▱" : attachment.Kind == "image" ? "▧" : "📎")} {attachment.Name}  ×",
                Tag = attachment,
                ToolTip = string.IsNullOrWhiteSpace(attachment.Path) ? attachment.Content : attachment.Path,
                Padding = new Thickness(8, 4, 8, 4), Margin = new Thickness(0, 0, 5, 0),
                Style = (Style)FindResource("ChipButton")
            };
            chip.Click += (_, _) => { _attachments.Remove((ChatAttachment)chip.Tag); RenderAttachments(); };
            AttachmentItemsPanel.Children.Add(chip);
        }
        InputContextText.Text = _attachments.Count == 0 ? $"{_layers.Length} 个图层 · 知识检索{(_useKnowledge ? "开启" : "关闭")}" : $"已附加 {_attachments.Count} 项 · 知识检索{(_useKnowledge ? "开启" : "关闭")}";
    }

    private async Task<List<Dictionary<string, string>>> BuildAttachmentPayload()
    {
        var result = new List<Dictionary<string, string>>();
        var imageBytesTotal = 0L;
        foreach (var item in _attachments)
        {
            if (item.Kind == "layer")
            {
                result.Add(new Dictionary<string, string> { ["name"] = item.Name, ["kind"] = item.Kind, ["content"] = item.Content });
                continue;
            }
            var content = "";
            var mediaType = "";
            var dataBase64 = "";
            try
            {
                var extension = Path.GetExtension(item.Path).ToLowerInvariant();
                var info = new FileInfo(item.Path);
                if (item.Kind == "image" && info.Length <= 4 * 1024 * 1024 && imageBytesTotal + info.Length <= 7 * 1024 * 1024)
                {
                    var bytes = await File.ReadAllBytesAsync(item.Path);
                    mediaType = extension switch { ".png" => "image/png", ".bmp" => "image/png", _ => "image/jpeg" };
                    if (extension == ".bmp")
                    {
                        var bitmap = new System.Windows.Media.Imaging.BitmapImage();
                        using (var source = new MemoryStream(bytes))
                        {
                            bitmap.BeginInit(); bitmap.CacheOption = System.Windows.Media.Imaging.BitmapCacheOption.OnLoad; bitmap.StreamSource = source; bitmap.EndInit();
                        }
                        var encoder = new System.Windows.Media.Imaging.PngBitmapEncoder();
                        encoder.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bitmap));
                        using var converted = new MemoryStream(); encoder.Save(converted); bytes = converted.ToArray();
                    }
                    if (bytes.Length <= 4 * 1024 * 1024 && imageBytesTotal + bytes.Length <= 7 * 1024 * 1024)
                    {
                        imageBytesTotal += bytes.Length;
                        dataBase64 = Convert.ToBase64String(bytes);
                    }
                }
                else if (extension is ".txt" or ".md" or ".py" or ".csv" or ".json" or ".geojson" && info.Length <= 96 * 1024)
                    content = await File.ReadAllTextAsync(item.Path, Encoding.UTF8);
            }
            catch { content = "文件内容无法读取；可通过路径在 ArcGIS Pro 中加载或检查。"; }
            result.Add(new Dictionary<string, string> { ["name"] = item.Name, ["path"] = item.Path, ["kind"] = item.Kind, ["content"] = content, ["media_type"] = mediaType, ["data_base64"] = dataBase64 });
        }
        return result;
    }

    private void RunArcPyScript()
    {
        var open = new OpenFileDialog { Title = "选择 ArcPy 脚本", Filter = "Python 脚本 (*.py)|*.py" };
        if (open.ShowDialog() != true) return;
        if (!File.Exists(_arcpyPython))
        {
            MessageBox.Show("未检测到 ArcGIS Pro Python 环境，请先在桌面端检测并配置 ArcPy。", "ArcPy 环境不可用", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        if (MessageBox.Show($"运行前请确认脚本内容可信：\n{open.FileName}\n\n脚本以当前 Windows 用户权限执行。是否继续？", "确认运行 ArcPy 脚本", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes) return;
        _ = ExecuteArcPy(open.FileName);
    }

    private async Task ShowSharedScripts()
    {
        if (!await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/scripts");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var scripts = data.RootElement.GetProperty("scripts").EnumerateArray().Select(item => new
            {
                Id = item.GetProperty("id").GetString() ?? "",
                Name = item.GetProperty("name").GetString() ?? "未命名脚本",
                Source = item.GetProperty("source").GetString() ?? "desktop",
                State = item.GetProperty("state").GetString() ?? "draft"
            }).ToArray();
            var menu = new ContextMenu { MaxHeight = 360 };
            foreach (var script in scripts)
            {
                var item = new MenuItem { Header = $"{script.Name}　·　{(script.Source == "plugin" ? "插件" : "桌面端")} · {script.State}" };
                item.Click += async (_, _) =>
                {
                    try
                    {
                        var record = await GetSharedScript(script.Id);
                        var code = record.GetProperty("code").GetString() ?? "";
                        var name = record.GetProperty("name").GetString() ?? script.Name;
                        AddMessage("小鱼智能", $"已从共享脚本库载入【{name}】。运行前请检查完整代码，并在确认卡中确认执行。");
                        AddSharedScriptCard(script.Id, name, code, "来自共享脚本库，可在桌面端和 ArcGIS Pro 插件之间同步。运行前将显示完整代码并要求确认。");
                    }
                    catch (Exception ex) { AddMessage("小鱼智能", "读取共享脚本失败：" + ex.Message); }
                };
                menu.Items.Add(item);
            }
            if (menu.Items.Count == 0) menu.Items.Add(new MenuItem { Header = "共享脚本库为空。请先在桌面端 Python 脚本页保存脚本。", IsEnabled = false });
            menu.PlacementTarget = SkillsButton;
            menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom;
            menu.IsOpen = true;
        }
        catch (Exception ex) { AddMessage("小鱼智能", "读取共享脚本库失败：" + ex.Message); }
    }

    private async Task ExecuteArcPy(string script)
    {
        _busy = true; SendButton.Visibility = Visibility.Collapsed; StopButton.Visibility = Visibility.Visible;
        try
        {
            var taskId = await StartRemoteTask("ArcGIS Pro · ArcPy 脚本", script);
            var executionCard = AddExecutionCard("ArcPy 脚本", "启动 ArcGIS Pro Python 环境", "运行脚本并收集输出", "记录执行状态和结果");
            var start = new ProcessStartInfo(_arcpyPython) { UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true };
            start.ArgumentList.Add(script);
            _scriptProcess = Process.Start(start) ?? throw new InvalidOperationException("无法启动 ArcPy Python 进程。");
            ConnectionText.Text = "ArcPy 脚本正在独立进程中运行…";
            var stdout = _scriptProcess.StandardOutput.ReadToEndAsync();
            var stderr = _scriptProcess.StandardError.ReadToEndAsync();
            await _scriptProcess.WaitForExitAsync();
            var output = await stdout; var error = await stderr;
            if (_scriptProcess.ExitCode == 0)
                CompleteExecutionCard(executionCard, "ArcPy 脚本执行完成", "脚本文件", Path.GetFileName(script), string.IsNullOrWhiteSpace(output) ? "脚本已成功结束。" : output);
            else
            {
                executionCard.Children.Clear(); executionCard.Children.Add(new TextBlock { Text = "❌  ArcPy 脚本执行失败", FontWeight = FontWeights.Bold, Foreground = Brushes.Firebrick });
                executionCard.Children.Add(new TextBlock { Text = error, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0) });
            }
            AddMessage("小鱼智能", _scriptProcess.ExitCode == 0 ? "ArcPy 脚本执行完成。\n\n" + output : "ArcPy 脚本执行失败。\n\n" + error);
            await FinishRemoteTask(taskId, _scriptProcess.ExitCode == 0, output, script, error);
            ConnectionText.Text = _scriptProcess.ExitCode == 0 ? "ArcPy 执行完成" : "ArcPy 执行失败";
        }
        catch (Exception ex) { AddMessage("小鱼智能", "ArcPy 运行错误：" + ex.Message); }
        finally { _scriptProcess?.Dispose(); _scriptProcess = null; _busy = false; SendButton.Visibility = Visibility.Visible; StopButton.Visibility = Visibility.Collapsed; }
    }

    private void Stop_Click(object sender, RoutedEventArgs e)
    {
        if (_scriptProcess is { HasExited: false }) { _scriptCancellationRequested = true; try { _scriptProcess.Kill(true); } catch { } }
        else if (_requestCts != null) { _requestCts.Cancel(); ConnectionText.Text = "已请求停止模型输出…"; }
        else ConnectionText.Text = "当前任务正在执行。";
    }

    private async void NewChat_Click(object sender, RoutedEventArgs e)
    {
        if (_externalMode) ExternalAssistant_Click(sender, e);
        MessageStack.Children.Clear(); _chatHistory.Clear(); AddWelcome();
        await CreateSession();
    }

    private void ExternalAssistant_Click(object sender, RoutedEventArgs e)
    {
        _externalMode = !_externalMode;
        ExternalWorkspacePanel.Visibility = _externalMode ? Visibility.Visible : Visibility.Collapsed;
        ConversationScroll.Visibility = _externalMode ? Visibility.Collapsed : Visibility.Visible;
        ExternalAssistantButton.Content = _externalMode ? "↩" : "↗";
        ExternalAssistantButton.ToolTip = _externalMode ? "返回内部助手" : "打开外部助手接入";
        if (_externalMode)
        {
            PromptBox.ToolTip = "输入要交给 Codex、WorkBuddy 等外部助手的 GIS 任务；Enter 复制指令，Shift+Enter 换行";
            PromptBox.Focus();
        }
        else
        {
            PromptBox.ToolTip = "输入 GIS 任务；Enter 发送，Shift+Enter 换行";
            PromptBox.Focus();
            ConversationScroll.ScrollToEnd();
        }
    }

    private void ExternalDirect_Click(object sender, RoutedEventArgs e)
    {
        if (_externalMode) ExternalAssistant_Click(sender, e);
        PromptBox.Focus();
    }

    private void ExternalHandoff_Click(object sender, RoutedEventArgs e) => CopyExternalTask();

    private void CopyExternalTask()
    {
        var task = PromptBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(task))
        {
            ConnectionText.Text = "请先在下方输入要交给外部助手的 GIS 任务";
            PromptBox.Focus();
            return;
        }
        var instruction = "请根据我当前 ArcGIS Pro 工程上下文协助分析以下 GIS 任务。先给出可核对的操作计划，不要声称已经执行；任何工程或数据修改都必须回到小鱼智能插件确认后再执行。"
            + "\n工程：" + (ProjectText.Text ?? "未知")
            + "\n任务：" + task
            + "\n工程上下文：" + (ContextSummary.Text ?? "")
            + "\n地图与坐标系：" + (MapText.Text ?? "");
        if (_attachments.Count > 0)
            instruction += "\n附件路径：" + string.Join("；", _attachments.Select(item => item.Name + "（" + item.Path + "）"));
        Clipboard.SetText(instruction);
        PromptBox.Clear();
        ConnectionText.Text = "交接指令已复制 · 可粘贴到外部助手";
    }

    private void ShowLegacyExternalAssistantDialog(object sender, RoutedEventArgs e)
    {
        var dialog = new Window
        {
            Title = "外部助手接入",
            Owner = Window.GetWindow(this),
            Width = 680,
            Height = 460,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Background = new SolidColorBrush(Color.FromRgb(238, 244, 252)),
            ResizeMode = ResizeMode.NoResize
        };
        var grid = new Grid { Margin = new Thickness(16), Background = Brushes.Transparent };
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition()); grid.ColumnDefinitions.Add(new ColumnDefinition());
        var intro = new TextBlock { Text = "你可以在这里和小鱼智能对话，或把工程交给第三方助手。任选一种方式开始。", FontSize = 14, FontWeight = FontWeights.SemiBold, Foreground = new SolidColorBrush(Color.FromRgb(23, 61, 112)), Margin = new Thickness(2, 0, 0, 14), TextWrapping = TextWrapping.Wrap };
        Grid.SetRow(intro, 0); Grid.SetColumnSpan(intro, 2); grid.Children.Add(intro);
        var cardBackground = Brushes.White;
        var cardBorder = new SolidColorBrush(Color.FromRgb(220, 232, 248));
        var primaryText = new SolidColorBrush(Color.FromRgb(23, 61, 112));
        var secondaryText = new SolidColorBrush(Color.FromRgb(101, 125, 157));
        var mcp = new Border { Background = cardBackground, BorderBrush = cardBorder, BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(13), Padding = new Thickness(15), Margin = new Thickness(0, 0, 7, 0), VerticalAlignment = VerticalAlignment.Top };
        var mcpStack = new StackPanel();
        mcpStack.Children.Add(new TextBlock { Text = "◉   直接和小鱼智能对话", FontSize = 15, FontWeight = FontWeights.SemiBold, Foreground = primaryText, Margin = new Thickness(0, 0, 0, 8) });
        mcpStack.Children.Add(new TextBlock { Text = "在下方输入消息，使用小鱼智能现有的 GIS 对话能力。", TextWrapping = TextWrapping.Wrap, Foreground = secondaryText, Margin = new Thickness(0, 0, 0, 14) });
        var mcpButton = new Button { Content = "开始对话", Padding = new Thickness(13, 7, 13, 7), HorizontalAlignment = HorizontalAlignment.Left, Background = new SolidColorBrush(Color.FromRgb(242, 247, 255)), Foreground = new SolidColorBrush(Color.FromRgb(23, 111, 200)), BorderBrush = cardBorder };
        mcpButton.Click += (_, _) => dialog.Close();
        mcpStack.Children.Add(mcpButton); mcp.Child = mcpStack; Grid.SetRow(mcp, 1); Grid.SetColumn(mcp, 0); grid.Children.Add(mcp);
        var copy = new Border { Background = cardBackground, BorderBrush = cardBorder, BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(13), Padding = new Thickness(15), Margin = new Thickness(7, 0, 0, 0), VerticalAlignment = VerticalAlignment.Top };
        var copyStack = new StackPanel();
        copyStack.Children.Add(new TextBlock { Text = "↗   交给第三方助手", FontSize = 15, FontWeight = FontWeights.SemiBold, Foreground = primaryText, Margin = new Thickness(0, 0, 0, 8) });
        copyStack.Children.Add(new TextBlock { Text = "复制工程命令，粘贴到 Codex、WorkBuddy 等助手。外部建议带回后仍须在本插件确认执行。", TextWrapping = TextWrapping.Wrap, Foreground = secondaryText, Margin = new Thickness(0, 0, 0, 14) });
        var copyButton = new Button { Content = "复制工程任务说明", Padding = new Thickness(13, 7, 13, 7), HorizontalAlignment = HorizontalAlignment.Left, Background = new SolidColorBrush(Color.FromRgb(242, 247, 255)), Foreground = new SolidColorBrush(Color.FromRgb(23, 111, 200)), BorderBrush = cardBorder };
        copyButton.Click += (_, _) => { Clipboard.SetText("请根据我当前 ArcGIS Pro 工程上下文协助分析 GIS 任务。先提出清晰的操作计划，不要声称已经执行。任何修改都必须回到小鱼智能插件确认后操作。\n工程：" + (ProjectText.Text ?? "未知") + "\n当前上下文：" + ContextSummary.Text); dialog.Close(); };
        copyStack.Children.Add(copyButton); copy.Child = copyStack; Grid.SetRow(copy, 1); Grid.SetColumn(copy, 1); grid.Children.Add(copy);
        var composer = new Border { Background = cardBackground, BorderBrush = cardBorder, BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(13), Padding = new Thickness(10), Margin = new Thickness(0, 14, 0, 0) };
        var composerGrid = new Grid(); composerGrid.ColumnDefinitions.Add(new ColumnDefinition()); composerGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        var taskInput = new TextBox { MinHeight = 48, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, BorderThickness = new Thickness(0), Background = Brushes.Transparent, Foreground = primaryText, CaretBrush = primaryText, ToolTip = "输入要交给外部助手的 GIS 任务", VerticalContentAlignment = VerticalAlignment.Center };
        taskInput.Text = "";
        var sendTask = new Button { Content = "↑", MinWidth = 42, MinHeight = 40, Padding = new Thickness(10, 7, 10, 7), Margin = new Thickness(8, 0, 0, 0), VerticalAlignment = VerticalAlignment.Bottom, Background = new SolidColorBrush(Color.FromRgb(22, 120, 232)), Foreground = Brushes.White, BorderBrush = new SolidColorBrush(Color.FromRgb(22, 120, 232)), ToolTip = "复制交接指令" };
        sendTask.Click += (_, _) => { if (string.IsNullOrWhiteSpace(taskInput.Text)) { MessageBox.Show("先输入要交接的 GIS 任务。", "外部助手"); return; } Clipboard.SetText("请根据我当前 ArcGIS Pro 工程上下文协助分析 GIS 任务。先提出操作计划，不要声称已经执行；任何修改都必须回到小鱼智能插件确认。\n工程：" + ProjectText.Text + "\n任务：" + taskInput.Text + "\n上下文：" + ContextSummary.Text); dialog.Close(); };
        taskInput.PreviewKeyDown += (_, args) =>
        {
            if (args.Key == Key.Enter && (Keyboard.Modifiers & ModifierKeys.Shift) == 0)
            {
                args.Handled = true;
                sendTask.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            }
        };
        composerGrid.Children.Add(taskInput); Grid.SetColumn(sendTask, 1); composerGrid.Children.Add(sendTask); composer.Child = composerGrid; Grid.SetRow(composer, 2); Grid.SetColumnSpan(composer, 2); grid.Children.Add(composer);
        dialog.Content = grid; dialog.ShowDialog();
    }
    private async void History_Click(object sender, RoutedEventArgs e)
    {
        if (_externalMode) ExternalAssistant_Click(sender, e);
        if (!await EnsureBridge()) { MessageBox.Show("请先连接桌面端，查看共享会话历史。", "对话历史"); return; }
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/sessions");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var menu = new ContextMenu();
            foreach (var session in data.RootElement.GetProperty("sessions").EnumerateArray())
            {
                var id = session.GetProperty("id").GetString() ?? "";
                var title = session.GetProperty("title").GetString() ?? "未命名会话";
                var item = new MenuItem { Header = title, Tag = id };
                var open = new MenuItem { Header = "打开对话" };
                open.Click += async (_, _) => await OpenSession(id, title);
                var rename = new MenuItem { Header = "重命名" };
                rename.Click += async (_, _) => await RenameSession(id, title);
                var delete = new MenuItem { Header = "删除…" };
                delete.Click += async (_, _) => await DeleteSession(id, title);
                item.Items.Add(open); item.Items.Add(rename); item.Items.Add(delete);
                menu.Items.Add(item);
            }
            if (menu.Items.Count == 0) menu.Items.Add(new MenuItem { Header = "暂无对话记录", IsEnabled = false });
            menu.PlacementTarget = this;
            menu.IsOpen = true;
        }
        catch (Exception ex) { MessageBox.Show("读取会话历史失败：" + ex.Message, "对话历史"); }
    }

    private async Task RenameSession(string id, string currentTitle)
    {
        var title = Microsoft.VisualBasic.Interaction.InputBox("输入新的对话名称：", "重命名对话", currentTitle).Trim();
        if (string.IsNullOrWhiteSpace(title) || title == currentTitle) return;
        using var request = Authorized(new HttpMethod("PATCH"), "/api/v1/sessions/" + Uri.EscapeDataString(id));
        request.Content = new StringContent(JsonSerializer.Serialize(new { title }), Encoding.UTF8, "application/json");
        using var response = await Client.SendAsync(request);
        if (!response.IsSuccessStatusCode) { MessageBox.Show("重命名失败，请确认桌面端服务仍在运行。", "对话管理"); return; }
        if (_sessionId == id) ProjectText.Text = title;
        History_Click(this, new RoutedEventArgs());
    }

    private async Task DeleteSession(string id, string title)
    {
        if (MessageBox.Show($"确定删除“{title}”及其中的全部消息吗？此操作无法撤销。", "删除对话", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes) return;
        using var request = Authorized(HttpMethod.Delete, "/api/v1/sessions/" + Uri.EscapeDataString(id));
        using var response = await Client.SendAsync(request);
        if (!response.IsSuccessStatusCode) { MessageBox.Show("删除失败，请确认桌面端服务仍在运行。", "对话管理"); return; }
        using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        var activeId = data.RootElement.TryGetProperty("active_conversation_id", out var active) ? active.GetString() ?? "" : "";
        if (_sessionId == id && !string.IsNullOrWhiteSpace(activeId)) await OpenSession(activeId, "新对话");
        History_Click(this, new RoutedEventArgs());
    }

    private async void Skills_Click(object sender, RoutedEventArgs e)
    {
        if (!await EnsureBridge()) return;
        await SyncSkillsFromDesktop();
        var menu = new ContextMenu { MaxHeight = 240 };
        foreach (var skill in _syncedSkills)
        {
            var name = skill.Name;
            var content = skill.Content;
            var item = new MenuItem { Header = "✦  " + name, ToolTip = "将此技能用于下一条 GIS 指令" };
            item.Click += (_, _) =>
            {
                PromptBox.Text = $"请按以下 GIS 技能执行任务：\n【{name}】\n{content}\n\n我的任务：\n" + PromptBox.Text;
                PromptBox.Focus(); PromptBox.CaretIndex = PromptBox.Text.Length;
            };
            menu.Items.Add(item);
        }
        if (menu.Items.Count == 0) menu.Items.Add(new MenuItem { Header = "桌面端尚未启用技能，请到 Skills 管理导入并启用。", IsEnabled = false });
        menu.PlacementTarget = SkillsButton; menu.Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom; menu.IsOpen = true;
    }

    private async Task ShowTaskHistory()
    {
        if (!await EnsureBridge()) return;
        try
        {
            using var request = Authorized(HttpMethod.Get, "/api/v1/tasks");
            using var response = await Client.SendAsync(request);
            response.EnsureSuccessStatusCode();
            using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var tasks = data.RootElement.GetProperty("tasks").EnumerateArray().Select(task => task.Clone()).ToArray();
            var list = new ListBox { MinWidth = 240, BorderThickness = new Thickness(0), Background = new SolidColorBrush(Color.FromRgb(246, 249, 254)), Margin = new Thickness(10) };
            var detail = new TextBox { IsReadOnly = true, TextWrapping = TextWrapping.Wrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, BorderThickness = new Thickness(0), Background = Brushes.White, Padding = new Thickness(14), Margin = new Thickness(0, 10, 10, 10) };
            var locate = new Button { Content = "◎  缩放到结果图层", Margin = new Thickness(0, 0, 8, 0), Padding = new Thickness(12, 6, 12, 6), IsEnabled = false };
            var openOutput = new Button { Content = "↗  打开输出位置", Padding = new Thickness(12, 6, 12, 6), IsEnabled = false };
            var resumeWorkflow = new Button { Content = "▶  从失败步骤继续", Margin = new Thickness(0, 0, 8, 0), Padding = new Thickness(12, 6, 12, 6), IsEnabled = false };
            string selectedLayer = "", selectedOutput = "";
            void FillTaskList(JsonElement[] rows, string preserveId = "")
            {
                list.Items.Clear();
                foreach (var task in rows)
                {
                    var name = task.TryGetProperty("name", out var n) ? n.GetString() : "GIS 任务";
                    var state = task.TryGetProperty("state", out var s) ? s.GetString() : "未知";
                    var when = task.TryGetProperty("started_at", out var start) ? start.GetString() : "";
                    var percent = task.TryGetProperty("progress", out var progress) && progress.ValueKind == JsonValueKind.Number ? progress.GetInt32() : 0;
                    list.Items.Add(new ListBoxItem { Content = $"{state}  ·  {name}\n{when}{(state == "运行中" ? $"  ·  {percent}%" : "")}", Tag = task });
                }
                var index = -1;
                if (!string.IsNullOrWhiteSpace(preserveId))
                    index = Enumerable.Range(0, list.Items.Count).FirstOrDefault(i => (list.Items[i] as ListBoxItem)?.Tag is JsonElement item && item.TryGetProperty("id", out var itemId) && itemId.GetString() == preserveId, -1);
                list.SelectedIndex = index >= 0 ? index : list.Items.Count > 0 ? 0 : -1;
            }
            void ShowSelected()
            {
                if (list.SelectedItem is not ListBoxItem selected || selected.Tag is not JsonElement task) return;
                string Value(string key) => task.TryGetProperty(key, out var value) && value.ValueKind != JsonValueKind.Null ? value.ToString() : "—";
                selectedOutput = Value("output_path");
                selectedLayer = "";
                if (task.TryGetProperty("result_layers_json", out var layersJson) && layersJson.ValueKind == JsonValueKind.String)
                {
                    try { using var layers = JsonDocument.Parse(layersJson.GetString() ?? "[]"); selectedLayer = layers.RootElement.EnumerateArray().Select(item => item.GetString()).FirstOrDefault(name => !string.IsNullOrWhiteSpace(name)) ?? ""; }
                    catch { }
                }
                var elapsed = task.TryGetProperty("elapsed_seconds", out var elapsedValue) && elapsedValue.ValueKind == JsonValueKind.Number ? $"{elapsedValue.GetDouble():F1} 秒" : "—";
                var workflowText = "—";
                try
                {
                    if (task.TryGetProperty("workflow_plan_json", out var planJson) && planJson.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(planJson.GetString()))
                    {
                        using var workflow = JsonDocument.Parse(planJson.GetString()!);
                        var completed = task.TryGetProperty("workflow_step_results_json", out var resultsJson) && resultsJson.ValueKind == JsonValueKind.String ? JsonDocument.Parse(resultsJson.GetString() ?? "[]") : JsonDocument.Parse("[]");
                        var current = task.TryGetProperty("workflow_step_index", out var currentValue) && currentValue.ValueKind == JsonValueKind.Number ? currentValue.GetInt32() : 0;
                        workflowText = string.Join("\n", workflow.RootElement.GetProperty("steps").EnumerateArray().Select((step, index) =>
                        {
                            var result = completed.RootElement.EnumerateArray().FirstOrDefault(item => item.TryGetProperty("index", out var stepIndex) && stepIndex.GetInt32() == index);
                            var state = result.ValueKind == JsonValueKind.Object && result.TryGetProperty("state", out var stepState) ? stepState.GetString() : index == current && Value("state") == "失败" ? "失败 · 可继续" : "待执行";
                            var stepTitle = step.TryGetProperty("summary", out var stepSummary) ? stepSummary.GetString() : step.GetProperty("tool_id").GetString();
                            var impact = step.TryGetProperty("impact", out var stepImpact) ? stepImpact.GetString() : "—";
                            return $"{index + 1}. {stepTitle} [{state}] · 影响：{impact}";
                        }));
                        completed.Dispose();
                    }
                }
                catch { }
                detail.Text = $"任务：{Value("name")}\n状态：{Value("state")}\n进度：{Value("progress")}% · {Value("progress_message")}\n开始时间：{Value("started_at")}\n结束时间：{Value("finished_at")}\n执行耗时：{elapsed}\n\n输入：\n{Value("input_summary")}\n\n输出路径：\n{selectedOutput}\n结果图层：\n{(string.IsNullOrWhiteSpace(selectedLayer) ? "—" : selectedLayer)}\n\n错误：\n{Value("error")}\n\n运行结果：\n{Value("result")}\n\n分阶段步骤：\n{workflowText}";
                locate.IsEnabled = !string.IsNullOrWhiteSpace(selectedLayer);
                openOutput.IsEnabled = !string.IsNullOrWhiteSpace(selectedOutput) && selectedOutput != "—";
                resumeWorkflow.IsEnabled = Value("state") == "失败" && task.TryGetProperty("workflow_plan_json", out var workflowPlanText) && workflowPlanText.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(workflowPlanText.GetString());
            }
            list.SelectionChanged += (_, _) => ShowSelected();
            FillTaskList(tasks);
            locate.Click += async (_, _) =>
            {
                if (string.IsNullOrWhiteSpace(selectedLayer)) return;
                if (!await ZoomToLayerByName(selectedLayer)) MessageBox.Show($"当前地图中找不到结果图层“{selectedLayer}”。", "定位结果");
            };
            openOutput.Click += (_, _) =>
            {
                if (string.IsNullOrWhiteSpace(selectedOutput) || selectedOutput == "—") return;
                try { Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{selectedOutput}\"") { UseShellExecute = true }); }
                catch (Exception ex) { MessageBox.Show("无法打开输出位置：" + ex.Message, "任务历史"); }
            };
            resumeWorkflow.Click += async (_, _) =>
            {
                if (list.SelectedItem is not ListBoxItem selected || selected.Tag is not JsonElement task || !task.TryGetProperty("id", out var taskId)) return;
                var resumed = await ResumeWorkflowTask(taskId.GetString() ?? "");
                if (!resumed.Ok) MessageBox.Show(resumed.Message, "继续工作流");
                else MessageBox.Show(resumed.Message, "继续工作流");
            };
            var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 0, 10, 10) };
            actions.Children.Add(locate); actions.Children.Add(openOutput); actions.Children.Add(resumeWorkflow);
            var detailPanel = new DockPanel(); DockPanel.SetDock(actions, Dock.Bottom); detailPanel.Children.Add(actions); detailPanel.Children.Add(detail);
            var body = new Grid();
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(0.42, GridUnitType.Star) });
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(0.58, GridUnitType.Star) });
            Grid.SetColumn(list, 0); Grid.SetColumn(detailPanel, 1); body.Children.Add(list); body.Children.Add(detailPanel);
            var title = new TextBlock { Text = "任务历史 · 桌面端与 ArcGIS Pro 同步", FontSize = 15, FontWeight = FontWeights.SemiBold, Foreground = new SolidColorBrush(Color.FromRgb(16, 47, 98)), Margin = new Thickness(14, 12, 14, 0) };
            var panel = new DockPanel(); DockPanel.SetDock(title, Dock.Top); panel.Children.Add(title); panel.Children.Add(body);
            var window = new Window { Title = "小鱼智能 · 任务历史", Content = panel, Width = 760, Height = 520, MinWidth = 600, MinHeight = 380, WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = Application.Current.MainWindow, Background = Brushes.White };
            if (list.Items.Count == 0) detail.Text = "暂无任务记录。\n桌面端和 ArcGIS Pro 的任务会显示在这里。";
            var historyTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
            historyTimer.Tick += async (_, _) =>
            {
                try
                {
                    var selectedId = (list.SelectedItem as ListBoxItem)?.Tag is JsonElement selectedTask && selectedTask.TryGetProperty("id", out var selectedTaskId) ? selectedTaskId.GetString() ?? "" : "";
                    using var refreshRequest = Authorized(HttpMethod.Get, "/api/v1/tasks");
                    using var refreshResponse = await Client.SendAsync(refreshRequest);
                    refreshResponse.EnsureSuccessStatusCode();
                    using var refreshData = JsonDocument.Parse(await refreshResponse.Content.ReadAsStringAsync());
                    tasks = refreshData.RootElement.GetProperty("tasks").EnumerateArray().Select(task => task.Clone()).ToArray();
                    FillTaskList(tasks, selectedId);
                    if (list.Items.Count == 0) detail.Text = "暂无任务记录。\n桌面端和 ArcGIS Pro 的任务会显示在这里。";
                }
                catch { }
            };
            window.Closed += (_, _) => historyTimer.Stop();
            historyTimer.Start();
            window.ShowDialog();
        }
        catch (Exception ex) { MessageBox.Show("读取任务历史失败：" + ex.Message, "任务历史"); }
    }

    private async Task OpenSession(string id, string title)
    {
        using (var activate = Authorized(HttpMethod.Post, "/api/v1/active-session"))
        {
            activate.Content = new StringContent(JsonSerializer.Serialize(new { id }), Encoding.UTF8, "application/json");
            using var activeResponse = await Client.SendAsync(activate);
            activeResponse.EnsureSuccessStatusCode();
        }
        using var request = Authorized(HttpMethod.Get, "/api/v1/sessions/" + Uri.EscapeDataString(id));
        using var response = await Client.SendAsync(request);
        response.EnsureSuccessStatusCode();
        using var data = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        MessageStack.Children.Clear(); _chatHistory.Clear(); _sessionId = id;
        foreach (var message in data.RootElement.GetProperty("messages").EnumerateArray())
        {
            var role = message.GetProperty("role").GetString() ?? "assistant";
            var content = message.GetProperty("content").GetString() ?? "";
            _chatHistory.Add(new Dictionary<string, string> { ["role"] = role, ["content"] = content });
            AddMessage(role == "user" ? "你" : "小鱼智能", content, role == "user");
        }
        ProjectText.Text = title;
    }
    private void Settings_Click(object sender, RoutedEventArgs e) => ShowPluginSettings();
    private void Help_Click(object sender, RoutedEventArgs e) => MessageBox.Show("Enter 发送，Shift+Enter 换行。复杂操作先确认参数。裁剪将调用 ArcGIS Pro Clip；运行 ArcPy 脚本前请先审阅脚本。", "使用帮助");

    private void Model_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (ModelBox.SelectedItem is ComboBoxItem item)
        {
            _providerId = item.Tag?.ToString() ?? "";
            _providerLabel = item.Content?.ToString() ?? "模型";
            if (InputContextText != null) InputContextText.Text = $"{_layers.Length} 个图层 · {_providerLabel}";
        }
    }

    internal void InvokeRibbonAction(string action)
    {
        switch (action)
        {
            case "assistant": PromptBox.Focus(); break;
            case "new": NewChat_Click(this, new RoutedEventArgs()); break;
            case "agents": PromptBox.Text = "请根据当前任务推荐合适的 GIS 智能体，并说明分工。"; PromptBox.Focus(); break;
            case "tools": More_Click(this, new RoutedEventArgs()); break;
            case "workflow": PromptBox.Text = "请根据我的 GIS 任务设计一个可复用的处理工作流，并列出每一步输入、输出和确认点。"; PromptBox.Focus(); break;
            case "knowledge": PromptBox.Text = "请根据桌面端知识库中与当前任务相关的内容提供建议。"; PromptBox.Focus(); break;
            case "scripts": _ = ShowSharedScripts(); break;
            case "history": _ = ShowTaskHistory(); break;
            case "models": Settings_Click(this, new RoutedEventArgs()); break;
            case "settings": ShowPluginSettings(); break;
        }
    }
}
