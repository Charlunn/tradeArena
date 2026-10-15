/* Status formatting only; existing entry points own authentication and polling. */
window.RoomRecovery = {
  describe(status = {}) {
    const stage = {queued:'等待恢复', preparing:'准备重放', replaying:'重放历史操作', ready:'恢复完成'}[status.stage] || '恢复中';
    const count = status.commands_total == null ? '' : ` · 已重放 ${status.commands_completed || 0} / ${status.commands_total} 条历史操作`;
    const elapsed = Math.max(0, Math.floor(Number(status.elapsed_seconds) || 0));
    return `${stage}${count} · 已用 ${Math.floor(elapsed / 60)}分${String(elapsed % 60).padStart(2, '0')}秒。操作数不代表耗时比例；完成后自动重连，恢复后的时钟保持暂停。`;
  }
};
