/* Local-only declaration workbook adapter. No scripts, macros or external links execute. */
(() => {
  'use strict';
  const encoder=new TextEncoder(),decoder=new TextDecoder();
  const headers=['时段','可买量上限','可卖量上限','挂牌日电量','挂牌价格','买卖方向','交易序列','交易单元id','交易单元名称','市场主体id','市场主体名称','市场主体类型','时段类型'];
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
  const xml=text=>{const doc=new DOMParser().parseFromString(text,'application/xml');if(doc.getElementsByTagName('parsererror').length)throw Error('工作簿 XML 格式错误');return doc;};
  const all=(node,name)=>[...node.getElementsByTagNameNS('*',name)];
  function crc32(bytes){let c=0xffffffff;for(const b of bytes){c^=b;for(let i=0;i<8;i++)c=(c>>>1)^((c&1)?0xedb88320:0);}return(c^0xffffffff)>>>0;}
  function zip(files){
    const chunks=[],central=[];let offset=0;
    for(const [path,text] of Object.entries(files)){
      const name=encoder.encode(path),data=encoder.encode(text),crc=crc32(data);
      const local=new Uint8Array(30+name.length),v=new DataView(local.buffer);
      v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);v.setUint16(6,0x800,true);v.setUint16(12,33,true);v.setUint32(14,crc,true);v.setUint32(18,data.length,true);v.setUint32(22,data.length,true);v.setUint16(26,name.length,true);local.set(name,30);
      const entry=new Uint8Array(46+name.length),e=new DataView(entry.buffer);
      e.setUint32(0,0x02014b50,true);e.setUint16(4,20,true);e.setUint16(6,20,true);e.setUint16(8,0x800,true);e.setUint16(14,33,true);e.setUint32(16,crc,true);e.setUint32(20,data.length,true);e.setUint32(24,data.length,true);e.setUint16(28,name.length,true);e.setUint32(42,offset,true);entry.set(name,46);
      chunks.push(local,data);central.push(entry);offset+=local.length+data.length;
    }
    const end=new Uint8Array(22),e=new DataView(end.buffer),size=central.reduce((n,c)=>n+c.length,0);
    e.setUint32(0,0x06054b50,true);e.setUint16(8,central.length,true);e.setUint16(10,central.length,true);e.setUint32(12,size,true);e.setUint32(16,offset,true);
    return new Blob([...chunks,...central,end],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
  }
  function create(rows, customHeaders=headers, sheetName="批量申报"){
    const column=n=>{let value="";for(n++;n>0;n=Math.floor((n-1)/26))value=String.fromCharCode(65+(n-1)%26)+value;return value;};
    const data=[customHeaders,...rows].map((row,r)=>`<row r="${r+1}">${row.map((value,c)=>typeof value==="number"&&Number.isFinite(value)?`<c r="${column(c)}${r+1}"><v>${value}</v></c>`:`<c r="${column(c)}${r+1}" t="inlineStr"><is><t xml:space="preserve">${esc(value)}</t></is></c>`).join('')}</row>`).join('');
    return zip({
      '[Content_Types].xml':'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
      '_rels/.rels':'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
      'xl/workbook.xml':`<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="${esc(sheetName.slice(0,31))}" sheetId="1" r:id="rId1"/></sheets></workbook>`,
      'xl/_rels/workbook.xml.rels':'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
      'xl/worksheets/sheet1.xml':`<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:${column(customHeaders.length-1)}${rows.length+1}"/><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="${customHeaders.length}" width="20" customWidth="1"/></cols><sheetData>${data}</sheetData></worksheet>`
    });
  }
  async function read(file){
    if(file.size>5*1024*1024)throw Error('工作簿不能超过 5 MB');
    const bytes=new Uint8Array(await file.arrayBuffer()),view=new DataView(bytes.buffer);let end=-1;
    for(let p=bytes.length-22;p>=Math.max(0,bytes.length-65557);p--)if(view.getUint32(p,true)===0x06054b50){end=p;break;}
    if(end<0)throw Error('不是有效的 XLSX 工作簿');
    const count=view.getUint16(end+10,true);if(count>1000)throw Error('工作簿文件过多');
    let p=view.getUint32(end+16,true),expanded=0;const entries=new Map();
    for(let n=0;n<count;n++){
      if(p+46>bytes.length||view.getUint32(p,true)!==0x02014b50)throw Error('工作簿目录损坏');
      const length=view.getUint16(p+28,true),extra=view.getUint16(p+30,true),comment=view.getUint16(p+32,true),name=decoder.decode(bytes.subarray(p+46,p+46+length));
      entries.set(name,{method:view.getUint16(p+10,true),flags:view.getUint16(p+8,true),crc:view.getUint32(p+16,true),size:view.getUint32(p+20,true),full:view.getUint32(p+24,true),offset:view.getUint32(p+42,true)});p+=46+length+extra+comment;
    }
    async function part(name){
      const e=entries.get(name);if(!e)throw Error('缺少工作簿文件：'+name);
      if(e.flags&1)throw Error('不支持加密工作簿');expanded+=e.full;if(e.full>5*1024*1024||expanded>10*1024*1024)throw Error('工作簿展开后过大');
      const o=e.offset;if(o+30>bytes.length||view.getUint32(o,true)!==0x04034b50)throw Error('工作簿内容损坏');
      const start=o+30+view.getUint16(o+26,true)+view.getUint16(o+28,true);if(start+e.size>bytes.length)throw Error('工作簿内容不完整');
      let data=bytes.subarray(start,start+e.size);
      if(e.method===8){const reader=new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();let total=0;const chunks=[];for(;;){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>e.full||total>5*1024*1024){await reader.cancel();throw Error('工作簿展开后过大');}chunks.push(value);}data=new Uint8Array(total);let at=0;for(const c of chunks){data.set(c,at);at+=c.length;}}
      else if(e.method!==0)throw Error('不支持此工作簿压缩方式');
      if(data.length!==e.full||crc32(data)!==e.crc)throw Error('工作簿校验失败');return xml(decoder.decode(data));
    }
    const workbook=await part('xl/workbook.xml'),sheet=all(workbook,'sheet')[0];if(!sheet)throw Error('工作簿没有数据表');
    const id=sheet.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships','id');
    const rel=all(await part('xl/_rels/workbook.xml.rels'),'Relationship').find(n=>n.getAttribute('Id')===id);
    if(!rel||rel.getAttribute('TargetMode')==='External')throw Error('不支持外部数据表');
    const target=rel.getAttribute('Target')||'',path=target.startsWith('/')?target.slice(1):'xl/'+target;
    if(path.includes('..')||!path.startsWith('xl/'))throw Error('数据表路径不受支持');
    const strings=entries.has('xl/sharedStrings.xml')?all(await part('xl/sharedStrings.xml'),'si').map(n=>all(n,'t').map(t=>t.textContent).join('')):[];
    const sheetDoc=await part(path),sheetRows=all(sheetDoc,'row');if(sheetRows.length>400)throw Error('申报模板行数过多');
    return sheetRows.map(row=>{const result=[];for(const cell of all(row,'c')){const ref=cell.getAttribute('r')||'',letters=ref.match(/^[A-Z]+/)?.[0];if(!letters)continue;let col=0;for(const c of letters)col=col*26+c.charCodeAt(0)-64;if(col>50)throw Error('申报模板列数过多');if(all(cell,'f').length)throw Error('申报单元格不能包含公式，请粘贴为数值');const value=all(cell,'v')[0]?.textContent??'';result[col-1]=cell.getAttribute('t')==='s'?(strings[Number(value)]??''):cell.getAttribute('t')==='inlineStr'?all(cell,'t').map(n=>n.textContent).join(''):value;}return result;});
  }
  function save(filename,blob){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function word(title,lines){
    const p=text=>`<w:p><w:r><w:t xml:space="preserve">${esc(text)}</w:t></w:r></w:p>`;
    const archive=zip({'[Content_Types].xml':'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>','_rels/.rels':'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>','word/document.xml':`<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${[title,...lines].map(p).join('')}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body></w:document>`});
    save(title+'.docx',new Blob([archive],{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}));
  }
  function printReport(title,lines){
    const w=window.open('','_blank');if(!w){notice('请允许本次报告窗口打开后打印或保存PDF。',true);return;}
    w.document.write(`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>${esc(title)}</title><style>body{font:14px/1.7 Arial,"Microsoft YaHei",sans-serif;color:#222;margin:30px}h1{font-size:22px}p{white-space:pre-wrap;overflow-wrap:anywhere}button{padding:8px 16px}@media print{button{display:none}body{margin:0}}@page{size:A4;margin:18mm}</style><h1>${esc(title)}</h1>${lines.map(line=>`<p>${esc(line)}</p>`).join('')}<button id="print">打印 / 另存为PDF</button></html>`);w.document.close();w.document.getElementById('print').onclick=()=>w.print();w.focus();
  }
  window.OfficeExport={excel:(title,cols,rows)=>save(title+'.xlsx',create(rows.map(row=>row.map(v=>typeof v==='string'&&/^-?(?:(?:0|[1-9]\d*)|(?:[1-9]\d{0,2}(?:,\d{3})+))(?:\.\d+)?$/.test(v)?Number(v.replaceAll(',','')):v)),cols,title)),word,printReport};
  window.DeclarationWorkbook={headers,create,read};
})();
