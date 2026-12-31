## description canvas
HTML pages shared at <board>/canvas/<n>. A page's opening part links its item,
<a href="<site address>/<board>/items/N"><board name>#N</a>; a refusal shows the address.
action: add (page, title) | update (revise page `number`; a revision is never a new add) | undo | history | list | read
(version= for an earlier one). Writes take sender=your session. Mark a decision's options with data-option="A".
A page a VM-held key writes is plain static HTML: no script, nothing loaded from outside (use <details> for fold-outs),
at most 20000 tags and comments, inline tags at most 64 deep.
Such a key only adds, and updates pages its own agent added from the same VM; a page names only items it moves or raised
the open question on, and a change of the page or its title shown beside that question asks it again.
