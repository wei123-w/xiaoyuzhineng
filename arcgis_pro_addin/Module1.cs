using ArcGIS.Desktop.Framework;
using ArcGIS.Desktop.Framework.Contracts;
using System.Windows;
using System.Windows.Threading;

namespace XiaoYuGIS.AddIn;

internal class Module1 : Module
{
    private static Module1? _instance;
    public static Module1 Current => _instance ??= (Module1)FrameworkApplication.FindModule("XiaoYuGIS_Module");
    protected override bool Initialize()
    {
        _instance = this;
        return true;
    }
}

internal abstract class RibbonActionButton : Button
{
    protected abstract string ActionName { get; }

    protected override void OnUpdate()
    {
        // 这些助手入口不依赖地图选择状态，始终保持可用。
        Enabled = true;
    }

    protected override void OnClick()
    {
        var pane = FrameworkApplication.DockPaneManager.Find("XiaoYuGIS_RightDockPane");
        if (pane == null) return;
        pane.IsVisible = true;
        pane.Activate();
        Application.Current.Dispatcher.BeginInvoke(new Action(() => XiaoYuPaneView.ActiveView?.InvokeRibbonAction(ActionName)));
    }
}

internal class ShowDockPaneButton : Button
{
    protected override void OnUpdate()
    {
        Enabled = true;
    }

    protected override void OnClick()
    {
        try
        {
            var pane = FrameworkApplication.DockPaneManager.Find("XiaoYuGIS_RightDockPane");
            if (pane == null)
            {
                MessageBox.Show("ArcGIS Pro 未找到小鱼助手面板（XiaoYuGIS_RightDockPane）。请检查加载项配置。", "小鱼智能 GIS 助手");
                return;
            }

            pane.IsVisible = true;
            pane.Activate();
        }
        catch (Exception ex)
        {
            MessageBox.Show($"打开小鱼助手面板失败：{ex.Message}", "小鱼智能 GIS 助手");
        }
    }
}

internal class NewChatButton : RibbonActionButton { protected override string ActionName => "new"; }
internal class AgentButton : RibbonActionButton { protected override string ActionName => "agents"; }
internal class ToolboxButton : RibbonActionButton { protected override string ActionName => "tools"; }
internal class WorkflowButton : RibbonActionButton { protected override string ActionName => "workflow"; }
internal class KnowledgeButton : RibbonActionButton { protected override string ActionName => "knowledge"; }
internal class PythonButton : RibbonActionButton { protected override string ActionName => "scripts"; }
internal class HistoryButton : RibbonActionButton { protected override string ActionName => "history"; }
internal class ModelSettingsButton : RibbonActionButton { protected override string ActionName => "models"; }
internal class PluginSettingsButton : RibbonActionButton { protected override string ActionName => "settings"; }
