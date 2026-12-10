# 本地通知中心与软件图标实施计划

> **执行说明：** 在当前工作区顺序实施，不新增或运行自动化测试；使用 Python 语法编译检查和图标文件结构核对。

**目标：** 移除不需要的头像入口，提供持久化的本地通知中心，并将提供的玻璃质感圆角 GIS 图标设置为应用图标。

**架构：** SQLite 保存通知和已读状态。任务结束由数据库层统一记录，主窗口周期观察插件连接变化，GIS 环境检测回调比较持久化状态摘要。Qt 通知面板展示和更新记录。启动器和主窗口共享 `resources` 中的 PNG/ICO 图标。

**技术栈：** Python 3.11+、SQLite、PySide6、Pillow（仅用于生成静态应用图标资源）。

## 全局约束

- 应用不增加账户、登录或远程通知能力。
- 通知种类限定为任务结果、插件连接变化和 GIS 环境检测结果变化。
- 通知最多展示最近 50 条；已读标志和删除已读记录保存在本地数据库。
- 通知写入异常不得中断 ArcPy、GIS 或环境检测流程。
- 遵守工作区约束，不新增或运行自动化测试。

---

### 任务一：数据库通知存储

**文件：**

- 修改：`xiaoyu_gis/database.py`

**接口：** `add_notification(kind, title, message, task_id=None)`、`list_notifications(limit=50)`、`count_unread_notifications()`、`mark_all_notifications_read()`、`clear_read_notifications()`。

- [x] 初始化时创建通知表；增加通知创建、列表、未读计数、已读和清理方法。
- [x] `finish_task` 只对首次结束的任务写入通知，并捕获通知存储失败，保证任务更新成功。

### 任务二：通知面板和事件接线

**文件：**

- 修改：`xiaoyu_gis/ui/main_window.py`
- 修改：`xiaoyu_gis/ui/styles.py`
- 修改：`xiaoyu_gis/ui/pages/settings.py`（如需传递检测完成事件）

- [x] 删除头像按钮和 `accountButton` 样式；保持顶部布局紧凑。
- [x] 将铃铛连接到本地通知弹出面板，展示最近 50 条，支持全部已读、清除已读、角标更新和任务/环境页面跳转。
- [x] 每 2 秒检查插件桥接连接状态，只在状态变化时写通知。
- [x] 环境检测结果摘要持久化；仅检测状态变化时新增环境通知。

### 任务三：生成与设置软件图标

**文件：**

- 新增：`resources/xiaoyu_gis_icon.png`
- 新增：`resources/xiaoyu_gis_icon.ico`
- 修改：`app.py`
- 修改：`xiaoyu_gis/ui/main_window.py`

- [x] 从 `玻璃质感GIS地球工具图标.png` 裁切圆角方形主体并移除外部深蓝底色，输出透明 PNG。
- [x] 从 PNG 生成多尺寸 Windows ICO，并在应用和窗口启动时设置图标。

### 任务四：说明与核对

**文件：**

- 修改：`README.md`
- 更新：本计划复选项

- [x] 记录头像移除、通知事件范围、通知数据位置及应用图标资源。
- [x] 执行 `python -m py_compile app.py xiaoyu_gis/database.py xiaoyu_gis/ui/main_window.py xiaoyu_gis/ui/styles.py`。
- [x] 核对 PNG/ICO 文件有效，通知由任务、桥接状态和环境检测三条路径产生。
