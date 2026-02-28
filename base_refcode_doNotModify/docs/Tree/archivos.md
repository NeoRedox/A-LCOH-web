A-LCOH-software/
│
├── Core/
│   └── run_scenario.py               # Ejemplo
│
├── modules/                          # Lógica de cálculo y etapas (Stages)
│   ├── stage_0_session_generation.py # Crea la estructura de carpetas maestras, identificadores únicos (UUID) y archivos base para guardar el escenario de la sesión actual.
│   ├── stage_1_power_profile.py      # Estandariza la curva o perfil energético de entrada (ej: energía solar o potencia constante) para la celda.
│   ├── stage_2_cell_design.py        # Instancia la celda de electrólisis en el plano micro ($1 cm^2$) y calcula su curva de polarización y cruce de gases.
│   ├── stage_3_plant_design.py       # Escala el modelo computacional de cada celda a un entorno industrial de Planta (Stacks y Trenes).
│   ├── echem.py                      # Corazón matemático y físico. Contiene Nernst, Tafel y algoritmos de termodinámica/cinética para la reacción.
│   ├── BOP_modeling.py               # Modela el "Balance of Plant" (BOP): hidrodinámica, bombas de agua, chiller y el manejo del calor desprendido por las ineficiencias.
│   ├── Current_density_search_agorithm.py # Algoritmo iterativo para encontrar el punto de operación exacto de densidad de corriente dada la potencia eléctrica disponible.
│   │
│   └── objects/                      # Clases POO (Programación Orientada a Objetos)
│       ├── Catalyst.py               # Modela el comportamiento del ánodo/cátodo, incluyendo cinéticas ($i_0$) y degradación (ej. disolución por encendidos/apagados).
│       ├── Membrane.py               # Objeto que simula el medio conductor (ej. Nafion), manejando su resistencia óhmica, permeabilidad de hidrógeno y adelgazamiento temporal.
│       ├── Electrolysis_cell.py      # Integra la Membrana y los Catalizadores, y funge como el validador conjunto de la electroquímica base.
│       └── Train_stacks.py           # Agrupa y multiplica el modelo de celdas para representar en términos de ingeniería grandes arreglos industriales.
│
├── docs/                             # Documentación técnica
│   ├── informe_fisicoquimica.tex     # Código fuente LaTeX con el reporte de la matemática del modelado (termodinámica, cinética, etc.).
│   └── informe_fisicoquimica.pdf     # (Entre otros archivos derivados) Resultante en PDF del reporte de ingeniería fisicoquímica recién creado.
│
├── LCOH-v1.5-40.ipynb                # Notebook original que modela integralmente el proyecto LCOH (Levelized Cost Of Hydrogen) interactuando como prototipo del software total.
│
├── requirements.txt                  # Listado de librerías y dependencias necesarias para que corra el software (numpy, pandas, scipy, etc.).
├── Dockerfile                        # Configuración para contenerizar el desarrollo en una imagen limpia de Python y JupyterLab.
├── docker-compose.yml                # Archivo para orquestar y levantar instantáneamente la aplicación Docker local.
│
├── CapexvsOpex/                      # Carpeta de salida por defecto o análisis financiero para los escenarios corridos.
├── Rendering Templates/              # Plantillas (generalmente Word o HTML) usadas para emitir reportes formateados post-simulación.
├── Templates/                        # Matrices y bases de datos CSV/Excel (.ej Catálogos de membranas GORE o catalizadores Iridium).
│
└── .gitignore / .git                 # Archivos clásicos de configuración del controlador de versiones Git.