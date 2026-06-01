async function loadRelationshipGraph(containerId, url) {
    const container = document.getElementById(containerId);
    if (!container) return;

    const response = await fetch(url);
    const graph = await response.json();
    if (!graph.nodes.length) {
        container.innerHTML = '<div style="color:#c9d6e3;padding:24px">No graph data available yet.</div>';
        return;
    }

    const width = container.clientWidth || 900;
    const height = container.clientHeight || 620;
    const svgNs = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNs, "svg");
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    container.replaceChildren(svg);

    const nodes = graph.nodes.map((node, index) => ({
        ...node,
        x: width / 2 + Math.cos(index) * width * 0.25,
        y: height / 2 + Math.sin(index) * height * 0.25,
        vx: 0,
        vy: 0
    }));
    const nodeById = new Map(nodes.map(node => [node.id, node]));
    const links = graph.links
        .map(link => ({...link, source: nodeById.get(link.source), target: nodeById.get(link.target)}))
        .filter(link => link.source && link.target);

    const linkGroup = document.createElementNS(svgNs, "g");
    const nodeGroup = document.createElementNS(svgNs, "g");
    svg.append(linkGroup, nodeGroup);

    const linkElements = links.map(link => {
        const line = document.createElementNS(svgNs, "line");
        line.setAttribute("stroke-width", Math.min(5, 1 + Math.log10((link.value_sat || 1) + 1)));
        linkGroup.appendChild(line);
        return line;
    });

    const nodeElements = nodes.map(node => {
        const group = document.createElementNS(svgNs, "g");
        const circle = document.createElementNS(svgNs, "circle");
        const label = document.createElementNS(svgNs, "text");
        const isAddress = node.type === "address";
        circle.setAttribute("r", isAddress ? 9 : 7);
        circle.setAttribute("fill", isAddress ? "#ffd43b" : "#4dabf7");
        circle.setAttribute("stroke", "#ffffff");
        circle.setAttribute("stroke-width", "1");
        label.textContent = node.label;
        label.setAttribute("x", "12");
        label.setAttribute("y", "4");
        group.append(circle, label);
        group.addEventListener("click", () => {
            if (node.href) window.location.href = node.href;
        });
        nodeGroup.appendChild(group);
        return group;
    });

    let dragged = null;
    nodeElements.forEach((element, index) => {
        element.addEventListener("pointerdown", event => {
            dragged = nodes[index];
            dragged.fx = event.offsetX;
            dragged.fy = event.offsetY;
            element.setPointerCapture(event.pointerId);
        });
        element.addEventListener("pointermove", event => {
            if (dragged === nodes[index]) {
                dragged.x = event.offsetX;
                dragged.y = event.offsetY;
                dragged.vx = 0;
                dragged.vy = 0;
            }
        });
        element.addEventListener("pointerup", () => { dragged = null; });
    });

    function tick() {
        for (const node of nodes) {
            node.vx += (width / 2 - node.x) * 0.0008;
            node.vy += (height / 2 - node.y) * 0.0008;
        }
        for (const link of links) {
            const dx = link.target.x - link.source.x;
            const dy = link.target.y - link.source.y;
            const distance = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
            const force = (distance - 120) * 0.002;
            const fx = dx / distance * force;
            const fy = dy / distance * force;
            link.source.vx += fx;
            link.source.vy += fy;
            link.target.vx -= fx;
            link.target.vy -= fy;
        }
        for (let i = 0; i < nodes.length; i++) {
            for (let j = i + 1; j < nodes.length; j++) {
                const a = nodes[i];
                const b = nodes[j];
                const dx = b.x - a.x;
                const dy = b.y - a.y;
                const distanceSq = Math.max(dx * dx + dy * dy, 25);
                const force = 80 / distanceSq;
                a.vx -= dx * force;
                a.vy -= dy * force;
                b.vx += dx * force;
                b.vy += dy * force;
            }
        }
        for (const node of nodes) {
            if (node !== dragged) {
                node.x = Math.max(20, Math.min(width - 20, node.x + node.vx));
                node.y = Math.max(20, Math.min(height - 20, node.y + node.vy));
            }
            node.vx *= 0.82;
            node.vy *= 0.82;
        }
        linkElements.forEach((line, index) => {
            const link = links[index];
            line.setAttribute("x1", link.source.x);
            line.setAttribute("y1", link.source.y);
            line.setAttribute("x2", link.target.x);
            line.setAttribute("y2", link.target.y);
        });
        nodeElements.forEach((element, index) => {
            const node = nodes[index];
            element.setAttribute("transform", `translate(${node.x}, ${node.y})`);
        });
        requestAnimationFrame(tick);
    }
    tick();
}
