// The store's 2.0.0 frontend used localStorage; upstream now uses idb-keyval.
const key = 'task-storage';
const marker = 'lazycat:2.0.0-history-imported';

function requestValue(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function migrateHistory() {
  const opening = indexedDB.open('keyval-store');
  opening.onupgradeneeded = () => opening.result.createObjectStore('keyval');
  const db = await requestValue(opening);
  try {
    const alreadyDone = await requestValue(db.transaction('keyval').objectStore('keyval').get(marker));
    if (alreadyDone) return;
    const old = JSON.parse(localStorage.getItem(key) || '{"state":{"tasks":[]},"version":0}');
    const response = await fetch('/api/lazycat_legacy_history', {cache: 'no-store'});
    if (!response.ok) throw new Error('读取旧版服务端历史失败');
    const serverTasks = await response.json();
    // Recheck the marker inside the write transaction for simultaneous tabs.
    const tx = db.transaction('keyval', 'readwrite');
    const store = tx.objectStore('keyval');
    const committed = new Promise((resolve, reject) => {
      tx.oncomplete = resolve;
      tx.onerror = tx.onabort = () => reject(tx.error || new Error('历史迁移未完成'));
    });
    const done = await requestValue(store.get(marker));
    if (!done) {
      const value = await requestValue(store.get(key));
      const current = value ? JSON.parse(value) : {state: {tasks: []}, version: 0};
      const tasks = new Map();
      for (const task of serverTasks) tasks.set(task.id, task);
      for (const task of old.state.tasks) {
        const server = tasks.get(task.id);
        // A completed local note may have edits that were never sent to
        // the backend. Use the server result for an unfinished local task.
        const merged = task.status === 'SUCCESS' && task.markdown
          ? {...server, ...task} : {...task, ...server};
        tasks.set(task.id, {...merged, formData: task.formData || server?.formData || {}});
      }
      for (const task of current.state.tasks) tasks.set(task.id, task);
      if (tasks.size) {
        current.state.tasks = [...tasks.values()].sort((a,b) => String(b.createdAt).localeCompare(String(a.createdAt)));
        current.state.currentTaskId ??= old.state.currentTaskId || current.state.tasks[0].id;
        store.put(JSON.stringify(current), key);
      }
      store.put(true, marker);
    }
    await committed;
  } finally {
    db.close();
  }
}

try {
  await migrateHistory();
} catch (error) {
  // A transient outage retains the source and lets the next page load retry.
  console.error('BiliNote history migration', error);
  const notice = document.createElement('p');
  notice.textContent = '旧笔记列表暂未导入，原记录已保留。请刷新页面重试。';
  document.body.prepend(notice);
}
