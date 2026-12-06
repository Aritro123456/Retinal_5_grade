import torch
from torch import nn
from torch.nn import functional as F


class Encoder(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.patch_size = config["patch_size"]
        size, dim = config["image_size"], config["dim"]
        if size % self.patch_size or dim % config["heads"]:
            raise ValueError("Image size and embedding dimensions must match patch size and heads")
        self.patch = nn.Conv2d(3, dim, self.patch_size, self.patch_size)
        self.position = nn.Parameter(torch.randn(1, (size // self.patch_size) ** 2, dim) * .02)
        layer = nn.TransformerEncoderLayer(dim, config["heads"], dim * 4, dropout=.1, batch_first=True, norm_first=True)
        self.transformer = nn.TransformerEncoder(layer, config["depth"])
        self.norm = nn.LayerNorm(dim)

    def tokens(self, image):
        return self.patch(image).flatten(2).transpose(1, 2) + self.position

    def forward(self, image):
        return self.norm(self.transformer(self.tokens(image))).mean(1)


class MaskedAutoencoder(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.encoder = Encoder(config)
        self.ratio = config["mask_ratio"]
        if not 0 < self.ratio < 1:
            raise ValueError("Mask ratio must be between zero and one")
        dim = config["dim"]
        self.mask = nn.Parameter(torch.zeros(1, 1, dim))
        layer = nn.TransformerEncoderLayer(dim, config["heads"], dim * 4, batch_first=True)
        self.decoder = nn.TransformerEncoder(layer, 2)
        self.output = nn.Linear(dim, 3 * config["patch_size"] ** 2)

    def forward(self, image):
        tokens = self.encoder.tokens(image)
        batch, count, dim = tokens.shape
        keep = max(1, int(count * (1 - self.ratio)))
        order = torch.rand(batch, count, device=image.device).argsort(1)
        visible = order[:, :keep]
        hidden = order[:, keep:]
        encoded = self.encoder.norm(self.encoder.transformer(tokens.gather(1, visible[..., None].expand(-1, -1, dim))))
        restored = self.mask.expand(batch, count, dim).clone()
        restored.scatter_(1, visible[..., None].expand(-1, -1, dim), encoded)
        predicted = self.output(self.decoder(restored + self.encoder.position))
        target = F.unfold(image, self.encoder.patch_size, stride=self.encoder.patch_size).transpose(1, 2)
        error = (predicted - target).square().mean(-1)
        return error.gather(1, hidden).mean()


class RetinaClassifier(nn.Module):
    def __init__(self, config, labels=14):
        super().__init__()
        self.config = config
        self.encoder = Encoder(config)
        dim = config["dim"]
        self.attention = nn.MultiheadAttention(dim, config["heads"], batch_first=True)
        self.norm = nn.LayerNorm(dim)
        self.head = nn.Sequential(nn.Linear(dim, dim), nn.GELU(), nn.Dropout(.1), nn.Linear(dim, labels))

    def forward(self, image):
        if image.ndim == 5:
            global_feature = self.encoder(image[:, 0])[:, None]
            local = torch.stack([self.encoder(image[:, i]) for i in range(1, image.shape[1])], 1)
            fused, _ = self.attention(global_feature, local, local, need_weights=False)
            return self.head(self.norm(global_feature + fused).squeeze(1))
        global_feature = self.encoder(image)[:, None]
        grid, overlap = self.config["local_grid"], self.config["local_overlap"]
        if grid < 1 or not 0 <= overlap < 1:
            raise ValueError("Invalid local patch configuration")
        height, width = image.shape[-2:]
        patches = []
        for y in range(grid):
            for x in range(grid):
                y0 = max(0, int((y - overlap / 2) * height / grid))
                y1 = min(height, int((y + 1 + overlap / 2) * height / grid))
                x0 = max(0, int((x - overlap / 2) * width / grid))
                x1 = min(width, int((x + 1 + overlap / 2) * width / grid))
                crop = F.interpolate(image[..., y0:y1, x0:x1], size=(height, width), mode="bilinear", align_corners=False)
                patches.append(self.encoder(crop))
        local = torch.stack(patches, 1)
        fused, _ = self.attention(global_feature, local, local, need_weights=False)
        return self.head(self.norm(global_feature + fused).squeeze(1))


def masked_loss(logits, targets, pos_weight=None):
    valid = targets >= 0
    if not valid.any():
        return logits.sum() * 0
    loss = F.binary_cross_entropy_with_logits(logits, targets.clamp(min=0), pos_weight=pos_weight, reduction="none")
    return loss[valid].mean()
