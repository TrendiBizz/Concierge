(() => {
  function cell(value) {
    let text = String(value ?? '');
    // Pasted page titles and rules are untrusted spreadsheet data.
    if (typeof value === 'string' && /^[\s\u0000-\u001f]*[=+@\-＝＋－＠]/u.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  }

  window.trendiReport = function (parent, label, filename, rows) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn';
    button.dataset.csvReport = '';
    button.textContent = label + ' (CSV)';
    button.addEventListener('click', () => {
      const csv = rows.map(row => row.map(cell).join(',')).join('\r\n');
      const url = URL.createObjectURL(new Blob(['\uFEFF', csv, '\r\n'], {type:'text/csv;charset=utf-8'}));
      const link = document.createElement('a');
      link.href = url;
      link.download = filename + '.csv';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    });
    parent.append(button);
  };
})();
