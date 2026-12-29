
# LOCAL IMAGE STUDIO
## Complete Product Specification & Engineering Blueprint

**Document:** `PROJECT_SPEC.md`  
**Version:** 1.0  
**Product Stage:** Polished Local-First Product  
**Platform:** macOS – Apple Silicon  
**Primary Hardware:** MacBook Pro M4 Pro, 24 GB Unified Memory  
**Primary Model:** Qwen Image 2.1  
**Interaction Paradigm:** ChatGPT-style conversational image editing  
**Deployment:** Fully local, offline-capable  
**Development Approach:** Claude Code assisted, milestone-driven implementation

---

# 1. PRODUCT VISION

## 1.1 Overview

Local Image Studio is a standalone, locally running AI image editing application designed around conversational interaction.

The application should combine the simplicity of ChatGPT with the capabilities of a professional AI image editing system.

Instead of exposing users to model nodes, pipelines, samplers, or complicated editing interfaces, the application should provide a natural conversation-based experience.

Users upload an image, describe what they want changed, receive an edited result, and continue refining that result through subsequent messages.

The entire inference pipeline should run locally.

No cloud inference APIs, external image-generation services, or mandatory internet connectivity should be required after installation and model downloads.

## 1.2 Core product philosophy

The product should follow five principles:

1. **Conversation first:** Image editing should feel like talking to an assistant.
2. **Local first:** Images, prompts, generated results, and model inference remain on the user's machine.
3. **Persistent intelligence:** The application should maintain conversation history and editing context across generations.
4. **Controlled inference:** The inference engine should manage model loading, memory, sequential execution, and recovery.
5. **Professional experience:** The UI should feel like a finished commercial application, not an AI research tool.

## 1.3 Primary use cases

### Use case A: Clothing replacement

A user uploads a portrait and asks:

"Replace my existing shirt with a premium white linen shirt. Keep my face, hairstyle, expression, body proportions, pose, hands, and background unchanged."

The system generates the edited image.

The user follows up:

"Make it light blue instead."

The system should use the previous generated image as the editing source, while retaining access to the original photograph.

### Use case B: Background replacement

"Replace the background with a modern luxury hotel lobby. Preserve the person exactly as they are."

### Use case C: Appearance modification

"Change the hairstyle to a short textured haircut. Keep the facial identity and expression unchanged."

### Use case D: Image enhancement

"Improve the lighting, sharpness, and overall photographic quality without making the image look artificial."

### Use case E: Iterative editing

"Make the jacket darker."

"Reduce the brightness slightly."

"Keep the previous background."

Each instruction should create a new version rather than destructively overwrite an earlier image.

---

# 2. TARGET HARDWARE AND CONSTRAINTS

## 2.1 Primary development machine

| Component | Specification |
|---|---|
| Device | MacBook Pro |
| Processor | Apple M4 Pro |
| Unified memory | 24 GB |
| Architecture | ARM64 |
| Acceleration | Apple Metal / MPS |
| Operating system | macOS |
| Python | 3.12 |
| Existing PyTorch | 2.16.0 |
| Existing ComfyUI | Installed locally |

## 2.2 Existing model inventory

The project must reuse the existing downloaded model files wherever compatible.

| Component | Existing file |
|---|---|
| Diffusion model | `qwen_image_2.1_int8_convrot.safetensors` |
| Text encoder | `qwen3vl_8b_int8_convrot.safetensors` |
| VAE | `qwen_image_2.1_vae_bf16.safetensors` |

The optional image-to-image prompt enhancement encoder may also be downloaded:

`qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot.safetensors`

Its necessity must be established by inspecting the actual official workflow.

Do not download duplicate model files.

## 2.3 Hardware limitations

The application must account for:

- 24 GB unified memory shared between macOS, applications, and inference.
- Apple MPS memory allocation behavior.
- Large model weights.
- Intermediate diffusion tensors.
- High-resolution input images.
- Memory fragmentation and accumulated temporary allocations.
- Thermal throttling during prolonged generation.

The application must never assume that GPU memory is equivalent to dedicated VRAM.

---

# 3. PRODUCT SCOPE

## 3.1 Core capabilities

The polished release must provide:

- ChatGPT-style conversational interface.
- Persistent conversations.
- Image uploads.
- Natural-language image editing.
- Sequential generation.
- Persistent inference worker.
- Generation history and image versioning.
- Image preview and comparison.
- Image downloads.
- Model status and memory monitoring.
- Offline operation after initial setup.
- Recovery from failed generation jobs.

## 3.2 Advanced editing capabilities

The application should additionally support:

- Image masking and inpainting.
- Brush-based selection.
- Eraser functionality.
- Automatic clothing-region selection.
- Reference image uploads.
- Original-image preservation.
- Output variation generation.
- Editing previous generations.
- Image dimension and quality controls.

## 3.3 Explicitly excluded from initial release

Do not spend initial development time implementing:

- Cloud model inference.
- Multi-user authentication.
- Cloud storage.
- Subscription management.
- Team collaboration.
- Distributed generation.
- Video generation.
- Training or fine-tuning models.
- Complex plugin marketplaces.

The product should remain focused on high-quality local image editing.

---

# 4. USER EXPERIENCE AND INTERFACE DESIGN

## 4.1 Design direction

The interface should follow the design language of modern AI conversational applications.

Reference qualities:

- ChatGPT's simplicity.
- Linear's visual discipline.
- Apple's native macOS refinement.
- Minimal visual clutter.
- Excellent typography.
- Smooth but restrained animations.

Avoid:

- Traditional image-editing dashboard layouts.
- Excessive panels.
- Large collections of settings.
- Bright gradients everywhere.
- Excessive borders and shadows.
- Node-based workflows.

## 4.2 Visual identity

**Recommended product name:** Local Image Studio

**Design theme:** Premium Graphite

### Color system

| Element | Color |
|---|---|
| Main background | `#171717` |
| Sidebar | `#202020` |
| Secondary surface | `#262626` |
| Primary text | `#F5F5F5` |
| Secondary text | `#A1A1AA` |
| Borders | `#343434` |
| Accent | `#10A37F` |
| Error | `#EF4444` |
| Warning | `#F59E0B` |

Use a restrained accent color. Most of the interface should remain neutral.

### Typography

Preferred:

- Inter
- SF Pro Display
- SF Pro Text

Use consistent font weights and compact typography.

### Component styling

- Rounded corners: 10–16 px.
- Subtle borders.
- Smooth hover transitions.
- Minimal shadows.
- Consistent spacing.
- Responsive image containers.
- Accessible contrast.

## 4.3 Main application layout

The application should have three primary areas.

### A. Sidebar

Width: approximately 250–280 px.

Components:

- Application logo and name.
- New conversation button.
- Search conversations.
- Recent conversations.
- Conversation grouping by date.
- Settings.
- Model status indicator.

Conversation groups:

- Today
- Yesterday
- Previous 7 days
- Older

Each conversation should have:

- Editable title.
- Last updated timestamp.
- Associated image thumbnail.
- Delete action.
- Rename action.

### B. Conversation area

This is the primary workspace.

It should support:

- User messages.
- Uploaded image attachments.
- Generated images.
- Generation progress.
- Assistant messages.
- Image version references.
- Error messages.
- Editing actions.

The conversation area should scroll independently from the sidebar.

### C. Composer

The message composer should remain fixed at the bottom of the conversation.

Components:

- Multiline prompt input.
- Image attachment button.
- Drag-and-drop support.
- Send button.
- Stop generation button when applicable.
- Model status indicator.

The composer should support:

- Enter to send.
- Shift + Enter for a new line.
- Paste images from clipboard.
- Multiple image attachments.
- Dragging images into the composer.

## 4.4 New conversation screen

The initial screen should be minimal.

Central heading:

"What would you like to create?"

Subheading:

"Describe an edit, upload a photograph, and let your local AI handle the rest."

The central composer should support image attachment immediately.

Suggested prompt examples:

- Replace clothing.
- Change the background.
- Improve portrait lighting.
- Restore an old photograph.

Do not overcrowd the initial screen with feature cards.

## 4.5 Generated image presentation

Generated images should appear directly inside the conversation.

Each image should have:

- Large preview.
- Original and generated comparison.
- Download action.
- Open in editor action.
- Regenerate action.
- Create variation action.
- Use as next editing source action.

Image metadata should be available in a collapsible details section.

## 4.6 Image viewer

Implement a dedicated image viewer.

Features:

- Zoom in and out.
- Fit to screen.
- Actual-size viewing.
- Pan.
- Full-screen mode.
- Before/after comparison.
- Download original output.

For comparison, implement a draggable vertical comparison slider.

Do not modify the original source image.

---

# 5. CONVERSATION AND IMAGE CONTEXT ENGINE

This is one of the most important product features.

A conventional chat history is insufficient for reliable image editing.

The application must maintain structured image context alongside conversation messages.

## 5.1 Conversation context

Each conversation must maintain:

- Conversation ID.
- Message history.
- Original uploaded images.
- Generated images.
- Current editing source.
- Parent-child image relationships.
- Previous editing instructions.
- Image version history.
- Selected reference images.

## 5.2 Image context behavior

Example:

1. User uploads `original.jpg`.
2. Model produces `edit_001.png`.
3. User asks to change the clothing color.
4. Model receives `edit_001.png` as the editing source.
5. Model produces `edit_002.png`.

The original remains accessible.

The application should expose an image-source selector:

- Continue from latest result.
- Continue from original image.
- Select an earlier version.

This behavior must be deterministic.

Never assume the model remembers the pixels of a previous image merely because the image appeared earlier in the conversation.

The correct image must be explicitly passed to the inference pipeline.

## 5.3 Context summarization

Maintain a compact editing context for each conversation.

Example:

```json
{
  "original_image": "image_original",
  "active_image": "image_002",
  "editing_history": [
    "Replace existing shirt with white linen shirt",
    "Change shirt color to light blue"
  ],
  "preservation_constraints": [
    "Preserve face",
    "Preserve pose",
    "Preserve body proportions",
    "Preserve background"
  ]
}
```

This context helps construct future editing requests.

It does not replace the actual image input.

## 5.4 Conversation persistence

Closing the application must not destroy conversations.

On restart:

- Restore previous conversations.
- Restore thumbnails.
- Restore image relationships.
- Restore the latest active editing source.
- Restore generation status where applicable.

Jobs that were running when the application closed should be marked as interrupted unless safely recoverable.

Do not silently pretend an interrupted generation completed.

---

# 6. INFERENCE ENGINE ARCHITECTURE

The inference engine is the most technically important part of the project.

It must be independent of the frontend and conversation management system.

## 6.1 Architectural principle

Separate model execution from application logic.

The UI should never directly manage model loading or GPU memory.

The backend should communicate with a dedicated inference service.

## 6.2 Recommended architecture

```text
                 LOCAL IMAGE STUDIO
                         |
             +-----------+-----------+
             |                       |
        FRONTEND                  BACKEND
        Next.js                  FastAPI
             |                       |
             |              +--------+--------+
             |              |                 |
             |         Conversation       Job Manager
             |           Manager              |
             |              |                 |
             |              |            FIFO Queue
             |              |                 |
             |              +--------+--------+
             |                       |
             |               INFERENCE SERVICE
             |                       |
             |             Persistent Worker
             |                       |
             |              Memory Manager
             |                       |
             |                Qwen Engine
             |                       |
             |                 Apple MPS
             |                       |
             |                Local Models
             |
             +---------- WebSocket Updates

                       LOCAL STORAGE
                            |
                     SQLite + Filesystem
```

## 6.3 Inference abstraction

Create an abstract inference interface.

Example:

```python
class ImageInferenceEngine:

    def load(self):
        raise NotImplementedError

    def unload(self):
        raise NotImplementedError

    def generate(
        self,
        image,
        prompt,
        settings
    ):
        raise NotImplementedError

    def get_status(self):
        raise NotImplementedError

    def get_memory_stats(self):
        raise NotImplementedError
```

The application must not depend on one specific inference implementation.

## 6.4 Runtime implementation strategy

Implement inference in two stages.

### Stage A: Headless ComfyUI adapter

Use the existing working model installation as the initial inference adapter.

ComfyUI must run without its graphical interface.

Use its execution API internally.

The user must never need to open its UI.

The adapter must:

- Submit a validated workflow.
- Pass image and prompt inputs.
- Track execution.
- Retrieve the output image.
- Report progress.
- Handle execution errors.

The workflow must use the actual installed model filenames.

This is an internal implementation detail, not part of the product interface.

### Stage B: Native inference adapter

Investigate direct model execution through the appropriate Qwen Image 2.1 pipeline.

Implement only after validating:

- Checkpoint compatibility.
- INT8 ConvRot weight compatibility.
- Text encoder compatibility.
- VAE compatibility.
- Apple MPS operator support.
- Memory requirements.
- Output consistency.

Do not assume a standard Diffusers pipeline can load the existing ComfyUI-specific INT8 checkpoint directly.

If conversion or a different model package is required, document the implications before downloading or converting anything.

Both adapters should implement the same inference interface.

## 6.5 Persistent model lifecycle

The inference service should load the required model components once and retain them for subsequent jobs when memory permits.

Expected lifecycle:

```text
APPLICATION START
       |
INITIALIZE WORKER
       |
CHECK MODEL FILES
       |
LOAD REQUIRED COMPONENTS
       |
WARM-UP / VALIDATION
       |
READY
       |
WAIT FOR JOB
       |
RUN GENERATION
       |
CLEAN TEMPORARY ALLOCATIONS
       |
UPDATE MEMORY STATUS
       |
WAIT FOR NEXT JOB
       |
REPEAT
```

The model must not be unnecessarily reloaded between every generation.

However, the system must support controlled unloading when memory pressure requires it.

## 6.6 Sequential generation

Only one generation should execute at a time on the target machine.

Implement a FIFO job queue.

Job states:

- CREATED
- QUEUED
- PREPARING
- RUNNING
- POSTPROCESSING
- COMPLETED
- FAILED
- CANCELLED
- INTERRUPTED

Each job should have:

- Job ID.
- Conversation ID.
- Source image ID.
- Prompt.
- Settings.
- Creation timestamp.
- Execution start time.
- Completion time.
- Progress.
- Error information.

Queued jobs should persist in the database.

A failed job must not block later jobs.

## 6.7 Memory management

Implement a dedicated memory manager.

Responsibilities:

- Monitor system memory.
- Monitor process memory.
- Monitor PyTorch MPS memory statistics where supported.
- Track model residency.
- Track generation allocations.
- Release temporary tensors.
- Release intermediate image data.
- Trigger supported cache cleanup.
- Detect memory pressure.
- Prevent unsafe concurrent inference.
- Provide recovery mechanisms.

Memory cleanup must distinguish between:

1. Model weights that should remain loaded.
2. Temporary tensors that should be released.
3. Framework allocator caches.
4. Memory held by macOS and other applications.

Do not call cache-clearing functions blindly after every generation.

Use measurements to determine whether cleanup is beneficial.

The application must never claim that all memory has been freed merely because a cache cleanup function was called.

## 6.8 Memory safety policy

Establish configurable thresholds.

Initial policy:

- Normal: generation allowed.
- Elevated pressure: warn and avoid unnecessary allocations.
- Critical pressure: stop accepting new generation work temporarily.
- Recovery: release temporary resources and re-evaluate.
- Unrecoverable failure: unload/restart inference worker safely.

The thresholds must be configurable and validated on actual hardware.

## 6.9 Cancellation

Users must be able to cancel queued jobs immediately.

Running-job cancellation depends on the inference backend.

If the backend cannot interrupt a running generation safely, show:

"Stopping after the current generation step."

Never claim that a running job has stopped until the backend confirms it.

---

# 7. IMAGE EDITING ENGINE

## 7.1 Main editing workflow

The editing engine should accept:

- Source image.
- Natural-language instruction.
- Optional mask.
- Optional reference images.
- Generation settings.
- Preservation constraints.

The engine should produce:

- Generated image.
- Job metadata.
- Timing information.
- Model execution information.
- Error information if applicable.

## 7.2 Prompt construction

Create a dedicated prompt builder.

Example:

User instruction:

"Change the shirt to navy blue."

Structured prompt:

```text
Change the person's existing shirt to a
navy blue shirt.

Preserve the person's facial identity,
facial features, hairstyle, expression,
body proportions, pose, and background.

Maintain realistic fabric texture,
natural folds, accurate lighting and shadows.

Only modify the requested clothing region.
```

Prompt construction should be conservative.

Do not append arbitrary preservation instructions if they contradict the user's request.

Allow the user to disable or modify automatic preservation guidance.

## 7.3 Masking and inpainting

The image editor should support:

- Brush selection.
- Eraser.
- Adjustable brush size.
- Zoom.
- Pan.
- Clear mask.
- Invert mask.
- Preview mask.
- Save mask.
- Apply mask to generation.

The mask must be stored independently from the source image.

Mask coordinate transformations must account for displayed image scaling and original image dimensions.

## 7.4 Clothing-specific editing

Clothing replacement is the primary use case.

The system should allow:

- Free-form natural-language outfit descriptions.
- Selection of clothing regions.
- Editing only selected regions.
- Optional reference clothing images.
- Repeated outfit variations.

Automatic segmentation should be implemented as an optional feature.

Do not make a segmentation model a mandatory dependency for the first release.

## 7.5 Identity preservation

Provide a user-facing preservation control.

Options:

- Standard preservation.
- Strong preservation.
- Custom mask.

Important: preservation is a generation objective, not a mathematical guarantee.

The system should not claim that facial identity is perfectly preserved unless it has a verified method for checking that claim.

---

# 8. IMAGE MANAGEMENT AND VERSIONING

## 8.1 Image entity

Every image should have:

- Unique ID.
- Conversation ID.
- File path.
- Original filename.
- Image type.
- Width.
- Height.
- Format.
- File size.
- Creation timestamp.
- Parent image ID.
- Associated generation ID.

Image types:

- ORIGINAL
- GENERATED
- REFERENCE
- MASK
- THUMBNAIL

## 8.2 Image versioning

Never overwrite an existing generated image.

Example:

```text
Conversation A
|
+-- original.jpg
|
+-- edit_001.png
|   |
|   +-- edit_002.png
|   |
|   +-- edit_003.png
|
+-- edit_004.png
```

This structure represents the relationship between generated images.

## 8.3 Image actions

Every generated image should support:

- Download.
- Open.
- Compare.
- Edit again.
- Generate variation.
- Use as source.
- Delete.

Deleting an image should not silently delete its parent image or unrelated versions.

---

# 9. DATABASE DESIGN

Use SQLite for the initial release.

Use SQLAlchemy or SQLModel for database access and Alembic for schema migrations.

## 9.1 Tables

### conversations

```text
id
title
created_at
updated_at
active_image_id
```

### messages

```text
id
conversation_id
role
content
message_type
created_at
```

### images

```text
id
conversation_id
parent_image_id
file_path
thumbnail_path
image_type
width
height
format
created_at
```

### generation_jobs

```text
id
conversation_id
source_image_id
output_image_id
prompt
settings_json
status
progress
created_at
started_at
completed_at
error_message
```

### masks

```text
id
image_id
file_path
created_at
```

### application_settings

```text
key
value
updated_at
```

Use foreign keys, indexes, transaction safety, and migrations.

Do not store large image binaries directly inside SQLite.

Store files on disk and