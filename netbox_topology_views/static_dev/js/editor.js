import { DataSet } from 'vis-data/esnext'
import { Network } from 'vis-network/esnext'

const container = document.getElementById('topology-editor-network')
const dataElement = document.getElementById('topology-editor-data')

if (container && dataElement) {
    const topologyNodes = JSON.parse(dataElement.textContent)
    const canEdit = container.dataset.canEdit === 'true'
    const saveStatus = document.getElementById('topology-save-status')
    const positionsUrl = container.dataset.positionsUrl

    let saveQueue = Promise.resolve()

    const nodes = new DataSet(
        topologyNodes.map((node) => ({
            id: node.id,
            label: node.label,
            title: `${node.object_type}: ${node.label}`,
            x: node.x,
            y: node.y,
            shape: 'box',
            margin: {
                top: 12,
                right: 16,
                bottom: 12,
                left: 16,
            },
            font: {
                face: 'Arial',
                size: 15,
            },
            borderWidth: 1,
            shapeProperties: {
                borderRadius: 6,
            },
        }))
    )

    const network = new Network(
        container,
        {
            nodes,
            edges: new DataSet([]),
        },
        {
            autoResize: true,
            physics: {
                enabled: false,
            },
            layout: {
                improvedLayout: false,
            },
            interaction: {
                hover: true,
                dragNodes: canEdit,
                dragView: true,
                zoomView: true,
                navigationButtons: false,
                keyboard: {
                    enabled: true,
                },
            },
            nodes: {
                color: {
                    background: '#e8eef7',
                    border: '#5276a5',
                    highlight: {
                        background: '#d5e5fa',
                        border: '#2864a0',
                    },
                    hover: {
                        background: '#dce9f8',
                        border: '#2864a0',
                    },
                },
            },
            edges: {
                smooth: false,
            },
        }
    )


    // Object search and live addition to the topology.
    if (canEdit) {
        const objectTypeSelect = document.getElementById('topology-object-type')
        const searchInput = document.getElementById('topology-object-search')
        const searchButton = document.getElementById('topology-object-search-button')
        const searchStatus = document.getElementById('topology-object-search-status')
        const searchResults = document.getElementById('topology-object-search-results')
        const searchUrl = container.dataset.searchUrl
        const addUrl = container.dataset.addUrl

        let searchTimer = null
        let searchSequence = 0

        const setSearchStatus = (message, className = 'text-muted') => {
            if (searchStatus) {
                searchStatus.textContent = message
                searchStatus.className = `small mt-2 ${className}`
            }
        }

        const renderSearchResults = (objects) => {
            searchResults.replaceChildren()

            if (objects.length === 0) {
                setSearchStatus('Объекты не найдены.')
                return
            }

            setSearchStatus(`Найдено объектов: ${objects.length}`)

            objects.forEach((object) => {
                const item = document.createElement('div')
                item.className = 'list-group-item d-flex flex-wrap align-items-center justify-content-between gap-3'

                const details = document.createElement('div')
                details.className = 'flex-grow-1'

                const name = document.createElement('div')
                name.className = 'fw-semibold'
                name.textContent = object.name

                const metadata = document.createElement('div')
                metadata.className = 'small text-muted'
                metadata.textContent = (object.metadata || []).join(' · ')

                details.append(name)

                if (metadata.textContent) {
                    details.append(metadata)
                }

                const addButton = document.createElement('button')
                addButton.type = 'button'
                addButton.className = 'btn btn-sm btn-outline-primary'
                addButton.textContent = 'Добавить'

                addButton.addEventListener('click', async () => {
                    addButton.disabled = true
                    addButton.textContent = 'Добавление…'

                    try {
                        const response = await fetch(addUrl, {
                            method: 'POST',
                            credentials: 'same-origin',
                            headers: {
                                'Content-Type': 'application/json',
                                'X-CSRFToken': window.CSRF_TOKEN,
                                'X-Requested-With': 'XMLHttpRequest',
                            },
                            body: JSON.stringify({
                                object_type: object.object_type,
                                object_id: object.id,
                            }),
                        })

                        const result = await response.json()

                        if (!response.ok) {
                            throw new Error(
                                result.detail || result.error || result.status ||
                                `HTTP ${response.status}`
                            )
                        }

                        const newNode = {
                            id: result.id,
                            label: result.name,
                            object_type: result.object_type,
                            url: result.url,
                            x: result.x,
                            y: result.y,
                        }

                        topologyNodes.push(newNode)

                        nodes.add({
                            id: newNode.id,
                            label: newNode.label,
                            title: `${newNode.object_type}: ${newNode.label}`,
                            x: newNode.x,
                            y: newNode.y,
                            shape: 'box',
                            margin: {
                                top: 12,
                                right: 16,
                                bottom: 12,
                                left: 16,
                            },
                            font: {
                                face: 'Arial',
                                size: 15,
                            },
                            borderWidth: 1,
                            shapeProperties: {
                                borderRadius: 6,
                            },
                        })

                        item.remove()
                        setSearchStatus(
                            `Объект ${newNode.label} добавлен.`,
                            'text-success'
                        )

                        network.focus(newNode.id, {
                            scale: Math.max(network.getScale(), 0.8),
                            animation: {
                                duration: 400,
                                easingFunction: 'easeInOutQuad',
                            },
                        })
                    } catch (error) {
                        console.error('Object addition failed:', error)
                        setSearchStatus(
                            `Не удалось добавить объект: ${error.message}`,
                            'text-danger'
                        )
                        addButton.disabled = false
                        addButton.textContent = 'Повторить'
                    }
                })

                item.append(details, addButton)
                searchResults.append(item)
            })
        }

        const searchObjects = async () => {
            const query = searchInput.value.trim()
            const objectType = objectTypeSelect.value
            const sequence = ++searchSequence

            searchResults.replaceChildren()

            if (query.length < 2) {
                setSearchStatus('Введите минимум 2 символа для поиска.')
                return
            }

            setSearchStatus('Поиск объектов…')

            try {
                const params = new URLSearchParams({
                    type: objectType,
                    q: query,
                })

                const response = await fetch(`${searchUrl}?${params}`, {
                    credentials: 'same-origin',
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest',
                    },
                })

                const result = await response.json()

                if (!response.ok) {
                    throw new Error(
                        result.detail || result.error || result.status ||
                        `HTTP ${response.status}`
                    )
                }

                if (sequence !== searchSequence) {
                    return
                }

                renderSearchResults(result)
            } catch (error) {
                if (sequence !== searchSequence) {
                    return
                }

                console.error('Object search failed:', error)
                setSearchStatus(
                    `Ошибка поиска: ${error.message}`,
                    'text-danger'
                )
            }
        }

        const scheduleSearch = () => {
            window.clearTimeout(searchTimer)
            searchTimer = window.setTimeout(searchObjects, 300)
        }

        objectTypeSelect?.addEventListener('change', () => {
            window.clearTimeout(searchTimer)
            searchSequence++
            searchResults.replaceChildren()

            if (searchInput.value.trim().length >= 2) {
                searchObjects()
            } else {
                setSearchStatus('Введите минимум 2 символа для поиска.')
            }
        })

        // Do not let vis-network handle keyboard shortcuts while searching.
        searchInput?.addEventListener('focus', () => {
            network.setOptions({
                interaction: {
                    keyboard: {
                        enabled: false,
                    },
                },
            })
        })

        searchInput?.addEventListener('blur', () => {
            network.setOptions({
                interaction: {
                    keyboard: {
                        enabled: true,
                    },
                },
            })
        })

        searchInput?.addEventListener('input', scheduleSearch)

        searchInput?.addEventListener('keydown', (event) => {
            if (event.key === 'Enter') {
                window.clearTimeout(searchTimer)
                searchObjects()
            }
        })

        searchButton?.addEventListener('click', () => {
            window.clearTimeout(searchTimer)
            searchObjects()
        })

        if (searchInput) {
            setSearchStatus('Введите минимум 2 символа для поиска.')
        }
    }

    network.on('dragEnd', (params) => {
        if (!canEdit || params.nodes.length === 0) {
            return
        }

        const currentPositions = network.getPositions(params.nodes)
        const positions = Object.entries(currentPositions).map(([id, point]) => ({
            id: Number(id),
            x: point.x,
            y: point.y,
        }))

        saveQueue = saveQueue
            .then(async () => {
                if (saveStatus) {
                    saveStatus.textContent = 'Сохранение…'
                    saveStatus.className = 'text-muted'
                }

                const response = await fetch(positionsUrl, {
                    method: 'PATCH',
                    credentials: 'same-origin',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': window.CSRF_TOKEN,
                        'X-Requested-With': 'XMLHttpRequest',
                    },
                    body: JSON.stringify({ positions }),
                })

                const result = await response.json()

                if (!response.ok) {
                    throw new Error(
                        result.detail || result.error || `HTTP ${response.status}`
                    )
                }

                if (saveStatus) {
                    saveStatus.textContent = 'Сохранено'
                    saveStatus.className = 'text-success'
                }
            })
            .catch((error) => {
                console.error('Topology position save failed:', error)

                if (saveStatus) {
                    saveStatus.textContent = `Ошибка сохранения: ${error.message}`
                    saveStatus.className = 'text-danger'
                }
            })
    })

    network.on('doubleClick', (params) => {
        if (params.nodes.length !== 1) {
            return
        }

        const node = topologyNodes.find(
            (item) => item.id === params.nodes[0]
        )

        if (node?.url) {
            window.location.assign(node.url)
        }
    })

    document.getElementById('topology-fit')?.addEventListener(
        'click',
        () => network.fit({
            animation: {
                duration: 300,
                easingFunction: 'easeInOutQuad',
            },
        })
    )

    document.getElementById('topology-zoom-in')?.addEventListener(
        'click',
        () => {
            const scale = network.getScale()
            network.moveTo({
                scale: Math.min(scale * 1.25, 3),
                animation: {
                    duration: 150,
                    easingFunction: 'easeInOutQuad',
                },
            })
        }
    )

    document.getElementById('topology-zoom-out')?.addEventListener(
        'click',
        () => {
            const scale = network.getScale()
            network.moveTo({
                scale: Math.max(scale / 1.25, 0.1),
                animation: {
                    duration: 150,
                    easingFunction: 'easeInOutQuad',
                },
            })
        }
    )

    if (topologyNodes.length > 0) {
        network.fit({
            animation: false,
        })
    }
}
